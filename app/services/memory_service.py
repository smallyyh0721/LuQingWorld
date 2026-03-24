"""
Memory service with lightweight long-term memory consolidation.
"""
from __future__ import annotations

import json
import math
import re
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.models.models import MemoryModel, MessageModel, SessionModel
from app.services.llm_engine import LLMEngine
from app.services.persona_manager import PersonaManager


class MemoryService:
    """Service for managing structured memories with forgetting curve."""

    DEFAULT_STABILITY = 1.0
    SEMANTIC_STABILITY = 30.0
    EPISODIC_STABILITY = 7.0
    REFLECTIVE_STABILITY = 14.0
    CONSOLIDATION_MIN_MESSAGES = 12

    def __init__(self, db: Session, llm_engine: Optional[LLMEngine] = None):
        self.db = db
        self.llm_engine = llm_engine or LLMEngine()
        self.persona_manager = PersonaManager()

    def calculate_retention(self, memory: MemoryModel) -> float:
        """Calculate current retention score using Ebbinghaus curve."""
        if memory.memory_type == "semantic":
            return max(0.95, min(1.0, float(memory.retention_score or 1.0)))

        if not memory.last_accessed:
            return memory.retention_score

        time_diff = datetime.now() - memory.last_accessed
        days_elapsed = time_diff.total_seconds() / 86400
        stability = max(0.1, float(memory.stability or self.DEFAULT_STABILITY))
        retention = math.exp(-days_elapsed / stability)
        return max(0.0, min(1.0, retention))

    def add_memory(
        self,
        user_id: str,
        persona_id: str,
        content: str,
        importance: float = 0.5,
        memory_type: str = "episodic",
        *,
        memory_key: Optional[str] = None,
        trigger_tags: Optional[List[str]] = None,
        meta: Optional[Dict[str, Any]] = None,
        stability: Optional[float] = None,
    ) -> MemoryModel:
        """Add a new memory."""
        resolved_stability = stability if stability is not None else self._default_stability(memory_type)
        memory = MemoryModel(
            user_id=user_id,
            persona_id=persona_id,
            content=content,
            memory_type=memory_type,
            memory_key=memory_key,
            trigger_tags_json=json.dumps(trigger_tags or [], ensure_ascii=False),
            meta_json=json.dumps(meta or {}, ensure_ascii=False),
            importance=importance,
            retention_score=1.0,
            stability=resolved_stability,
            access_count=0,
            created_at=datetime.now(),
            last_accessed=datetime.now(),
        )
        self.db.add(memory)
        self.db.commit()
        self.db.refresh(memory)
        return memory

    def upsert_semantic_memory(
        self,
        *,
        user_id: str,
        persona_id: str,
        memory_key: str,
        content: str,
        importance: float = 0.7,
        trigger_tags: Optional[List[str]] = None,
        meta: Optional[Dict[str, Any]] = None,
    ) -> MemoryModel:
        """Insert or update a durable semantic memory."""
        existing = (
            self.db.query(MemoryModel)
            .filter(
                MemoryModel.user_id == user_id,
                MemoryModel.persona_id == persona_id,
                MemoryModel.memory_type == "semantic",
                MemoryModel.memory_key == memory_key,
            )
            .first()
        )
        now = datetime.now()
        if existing:
            existing.content = content
            existing.importance = max(float(existing.importance or 0.0), float(importance))
            existing.trigger_tags_json = json.dumps(trigger_tags or [], ensure_ascii=False)
            existing.meta_json = json.dumps(meta or {}, ensure_ascii=False)
            existing.retention_score = 1.0
            existing.stability = self.SEMANTIC_STABILITY
            existing.last_accessed = now
            self.db.commit()
            self.db.refresh(existing)
            return existing

        return self.add_memory(
            user_id=user_id,
            persona_id=persona_id,
            content=content,
            importance=importance,
            memory_type="semantic",
            memory_key=memory_key,
            trigger_tags=trigger_tags,
            meta=meta,
            stability=self.SEMANTIC_STABILITY,
        )

    def get_relevant_memories(
        self,
        user_id: str,
        persona_id: str,
        limit: int = 5,
        min_retention: float = 0.3,
    ) -> List[MemoryModel]:
        """Generic memory lookup retained for compatibility."""
        memories = (
            self.db.query(MemoryModel)
            .filter(
                MemoryModel.user_id == user_id,
                MemoryModel.persona_id == persona_id,
                (MemoryModel.retention_score >= min_retention) | (MemoryModel.memory_type == "semantic"),
            )
            .order_by(MemoryModel.importance.desc(), MemoryModel.retention_score.desc())
            .limit(limit)
            .all()
        )
        for memory in memories:
            memory.access_count += 1
            memory.last_accessed = datetime.now()
            if memory.memory_type != "semantic":
                memory.stability = (memory.stability or self.DEFAULT_STABILITY) * 1.05
        self.db.commit()
        return memories

    def decay_memories(self, user_id: str, persona_id: str) -> int:
        """Apply forgetting curve decay to non-semantic memories."""
        memories = (
            self.db.query(MemoryModel)
            .filter(
                MemoryModel.user_id == user_id,
                MemoryModel.persona_id == persona_id,
                MemoryModel.memory_type != "semantic",
            )
            .all()
        )
        decayed_count = 0
        for memory in memories:
            memory.retention_score = self.calculate_retention(memory)
            decayed_count += 1
        self.db.commit()
        return decayed_count

    def get_memory_contents(
        self,
        user_id: str,
        persona_id: str,
        limit: int = 5,
    ) -> Optional[List[str]]:
        memories = self.get_relevant_memories(user_id, persona_id, limit)
        if not memories:
            return None
        return [m.content for m in memories]

    async def consolidate_memories(
        self,
        user_id: str,
        persona_id: str,
        *,
        force: bool = False,
    ) -> Dict[str, Any]:
        """Consolidate new messages for the active session of a user-persona pair."""
        session = (
            self.db.query(SessionModel)
            .filter(
                SessionModel.user_id == user_id,
                SessionModel.persona_id == persona_id,
            )
            .order_by(SessionModel.id.desc())
            .first()
        )
        if not session:
            return {
                "status": "no_session",
                "messages_processed": 0,
                "semantic_count": 0,
                "episodic_created": 0,
                "reflective_created": 0,
            }
        return await self.consolidate_session_memories(session.id, force=force)

    async def consolidate_session_memories(
        self,
        session_id: int,
        *,
        force: bool = False,
    ) -> Dict[str, Any]:
        """Summarize pending session messages into structured long-term memory."""
        session = self.db.query(SessionModel).filter(SessionModel.id == session_id).first()
        if not session:
            return {
                "status": "missing_session",
                "messages_processed": 0,
                "semantic_count": 0,
                "episodic_created": 0,
                "reflective_created": 0,
            }

        cursor = int(session.memory_cursor_message_id or 0)
        pending_messages = (
            self.db.query(MessageModel)
            .filter(
                MessageModel.session_id == session_id,
                MessageModel.id > cursor,
            )
            .order_by(MessageModel.id.asc())
            .all()
        )
        if not pending_messages:
            session.memory_dirty = 0
            self.db.commit()
            return {
                "status": "noop",
                "messages_processed": 0,
                "semantic_count": 0,
                "episodic_created": 0,
                "reflective_created": 0,
            }

        session.memory_dirty = 1
        if len(pending_messages) < self.CONSOLIDATION_MIN_MESSAGES and not force:
            self.db.commit()
            return {
                "status": "deferred",
                "messages_processed": len(pending_messages),
                "semantic_count": 0,
                "episodic_created": 0,
                "reflective_created": 0,
            }

        persona = self.persona_manager.load_persona(session.persona_id, session.persona_variant)
        prompt_messages = [
            {"role": "assistant" if msg.role == "ai" else "user", "content": msg.content}
            for msg in pending_messages
            if (msg.content or "").strip()
        ]
        existing_episodic_count = (
            self.db.query(MemoryModel)
            .filter(
                MemoryModel.user_id == session.user_id,
                MemoryModel.persona_id == session.persona_id,
                MemoryModel.memory_type == "episodic",
            )
            .count()
        )
        include_reflection = (existing_episodic_count + 1) % 3 == 0
        consolidated = await self._summarize_window(persona, prompt_messages, include_reflection=include_reflection)

        semantic_count = 0
        episodic_created = 0
        reflective_created = 0

        summary = str(consolidated.get("summary", "")).strip()
        trigger_tags = self._normalize_tags(consolidated.get("trigger_tags") or [])
        meta = {
            "session_id": session_id,
            "message_ids": [int(msg.id) for msg in pending_messages if msg.id],
        }
        if summary:
            self.add_memory(
                user_id=session.user_id,
                persona_id=session.persona_id,
                content=summary,
                importance=0.72,
                memory_type="episodic",
                trigger_tags=trigger_tags,
                meta=meta,
                stability=self.EPISODIC_STABILITY,
            )
            episodic_created = 1

        for fact in consolidated.get("facts", [])[:3]:
            key = str(fact.get("key", "")).strip()
            content = str(fact.get("content", "")).strip()
            if not key or not content:
                continue
            self.upsert_semantic_memory(
                user_id=session.user_id,
                persona_id=session.persona_id,
                memory_key=key,
                content=content,
                importance=float(fact.get("importance", 0.75) or 0.75),
                trigger_tags=self._normalize_tags(fact.get("trigger_tags") or trigger_tags),
                meta={"source": "consolidation"},
            )
            semantic_count += 1

        reflective_summary = str(consolidated.get("reflective_summary", "")).strip()
        if include_reflection and reflective_summary:
            (
                self.db.query(MemoryModel)
                .filter(
                    MemoryModel.user_id == session.user_id,
                    MemoryModel.persona_id == session.persona_id,
                    MemoryModel.memory_type == "reflective",
                )
                .delete()
            )
            self.db.commit()
            self.add_memory(
                user_id=session.user_id,
                persona_id=session.persona_id,
                content=reflective_summary,
                importance=0.8,
                memory_type="reflective",
                trigger_tags=trigger_tags,
                meta={"source": "consolidation"},
                stability=self.REFLECTIVE_STABILITY,
            )
            reflective_created = 1

        session.memory_cursor_message_id = int(pending_messages[-1].id or cursor)
        session.memory_dirty = 0
        self.db.commit()
        return {
            "status": "ok",
            "messages_processed": len(pending_messages),
            "semantic_count": semantic_count,
            "episodic_created": episodic_created,
            "reflective_created": reflective_created,
            "trigger_tags": trigger_tags,
        }

    async def _summarize_window(
        self,
        persona,
        prompt_messages: List[dict],
        *,
        include_reflection: bool,
    ) -> Dict[str, Any]:
        if not prompt_messages:
            return {"summary": "", "facts": [], "trigger_tags": [], "reflective_summary": ""}

        if persona is not None:
            try:
                result = await self.llm_engine.consolidate_memory_window(
                    persona=persona,
                    messages=prompt_messages,
                    include_reflection=include_reflection,
                )
                if result.get("summary") or result.get("facts"):
                    return result
            except Exception:
                pass

        return self._heuristic_consolidation(prompt_messages, include_reflection=include_reflection)

    def _heuristic_consolidation(self, prompt_messages: List[dict], *, include_reflection: bool) -> Dict[str, Any]:
        combined_user_text = " ".join(
            str(item.get("content", "")).strip()
            for item in prompt_messages
            if str(item.get("role", "")).lower() == "user"
        )
        facts = self._heuristic_extract_semantic_facts(combined_user_text)
        tags = self._heuristic_trigger_tags(prompt_messages, facts)
        summary = self._heuristic_summary(prompt_messages, tags)
        reflective_summary = self._heuristic_reflection(prompt_messages) if include_reflection else ""
        return {
            "summary": summary,
            "facts": facts[:3],
            "trigger_tags": tags[:6],
            "reflective_summary": reflective_summary,
        }

    def _heuristic_extract_semantic_facts(self, text: str) -> List[Dict[str, Any]]:
        value = " ".join((text or "").split()).strip()
        if not value:
            return []

        patterns = [
            (r"我叫([^\s，。！？,.!?]{1,20})", "user.profile.name", "名字是{value}"),
            (r"我的名字是([^\s，。！？,.!?]{1,20})", "user.profile.name", "名字是{value}"),
            (r"my name is ([a-zA-Z][a-zA-Z\s]{0,30})", "user.profile.name", "Name is {value}"),
            (r"我住在([^，。！？,.!?]{1,20})", "user.profile.location", "住在{value}"),
            (r"我在([^，。！？,.!?]{1,20})工作", "user.profile.job", "在{value}工作"),
            (r"我是([^，。！？,.!?]{1,20})", "user.profile.job", "是{value}"),
            (r"我喜欢([^，。！？,.!?]{1,20})", "user.preference.likes.{slug}", "喜欢{value}"),
            (r"我讨厌([^，。！？,.!?]{1,20})", "user.preference.dislikes.{slug}", "不喜欢{value}"),
            (r"我打算([^，。！？,.!?]{1,30})", "user.plan.next.{slug}", "打算{value}"),
            (r"我准备([^，。！？,.!?]{1,30})", "user.plan.next.{slug}", "准备{value}"),
            (r"我们一起([^，。！？,.!?]{1,30})", "relationship.shared.{slug}", "一起{value}"),
        ]

        facts: List[Dict[str, Any]] = []
        seen_keys = set()
        for pattern, key_template, content_template in patterns:
            match = re.search(pattern, value, re.IGNORECASE)
            if not match:
                continue
            raw = match.group(1).strip(" ，。！？,!?")
            slug = self._slugify(raw)
            key = key_template.replace("{slug}", slug)
            if key in seen_keys:
                continue
            facts.append(
                {
                    "key": key,
                    "content": content_template.format(value=raw),
                    "importance": 0.76 if key.startswith("user.profile") else 0.72,
                    "trigger_tags": [raw],
                }
            )
            seen_keys.add(key)
        return facts[:3]

    def _heuristic_trigger_tags(self, prompt_messages: List[dict], facts: List[Dict[str, Any]]) -> List[str]:
        tags: List[str] = []
        for fact in facts:
            tags.extend([str(tag).strip() for tag in fact.get("trigger_tags", []) if str(tag).strip()])

        corpus = " ".join(str(item.get("content", "")).lower() for item in prompt_messages)
        terms = re.findall(r"[\w\u4e00-\u9fff]+", corpus)
        stopwords = {"今天", "觉得", "然后", "就是", "这个", "那个", "我们", "你们", "因为", "所以"}
        for term in terms:
            if len(term) <= 1 or term in stopwords:
                continue
            if term not in tags:
                tags.append(term)
            if len(tags) >= 6:
                break
        return self._normalize_tags(tags)

    def _heuristic_summary(self, prompt_messages: List[dict], tags: List[str]) -> str:
        user_points = [
            " ".join(str(item.get("content", "")).split()).strip()
            for item in prompt_messages
            if str(item.get("role", "")).lower() == "user"
        ]
        assistant_points = [
            " ".join(str(item.get("content", "")).split()).strip()
            for item in prompt_messages
            if str(item.get("role", "")).lower() == "assistant"
        ]
        pieces: List[str] = []
        if user_points:
            pieces.append(f"这段时间用户主要聊到：{user_points[-2][:70]}")
        if len(user_points) > 1:
            pieces.append(f"之前还提到：{user_points[0][:70]}")
        if assistant_points:
            pieces.append(f"角色回应重点围绕：{assistant_points[-1][:70]}")
        if tags:
            pieces.append(f"关键词包括：{'、'.join(tags[:4])}")
        return "；".join(piece for piece in pieces if piece).strip("；")

    def _heuristic_reflection(self, prompt_messages: List[dict]) -> str:
        corpus = " ".join(str(item.get("content", "")).lower() for item in prompt_messages)
        if any(token in corpus for token in ("喜欢", "想你", "陪你", "抱抱", "miss you", "love")):
            return "最近互动里有明显的亲近和在意，关系在稳定升温。"
        if any(token in corpus for token in ("累", "加班", "烦", "难受", "stress")):
            return "最近对话里安慰和陪伴需求更强，关系重点是提供情绪支持。"
        return "最近互动延续了日常陪伴感，关系保持稳定。"

    def _default_stability(self, memory_type: str) -> float:
        if memory_type == "semantic":
            return self.SEMANTIC_STABILITY
        if memory_type == "reflective":
            return self.REFLECTIVE_STABILITY
        if memory_type == "episodic":
            return self.EPISODIC_STABILITY
        return self.DEFAULT_STABILITY

    def _normalize_tags(self, tags: List[Any]) -> List[str]:
        normalized: List[str] = []
        seen = set()
        for tag in tags:
            value = str(tag).strip()
            if not value or value in seen:
                continue
            normalized.append(value)
            seen.add(value)
        return normalized

    def _slugify(self, value: str) -> str:
        lowered = value.lower().strip()
        lowered = re.sub(r"[^\w\u4e00-\u9fff]+", "_", lowered)
        lowered = re.sub(r"_+", "_", lowered).strip("_")
        return lowered or "item"
