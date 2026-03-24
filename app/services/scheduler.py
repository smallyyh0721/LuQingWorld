"""
Scheduler service for background tasks.
Handles memory decay, neglect detection, and memory consolidation.
"""
from datetime import datetime, timedelta
from typing import Optional
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import and_, func
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models.models import MessageModel, MessageReviewEventModel, SessionModel, MemoryModel
from app.services.chat_service import ChatService
from app.services.chat_queue_service import ChatQueueService
from app.services.memory_service import MemoryService
from app.core.config import settings


class SchedulerService:
    """Background scheduler for automated tasks."""
    
    def __init__(self):
        self.scheduler: Optional[AsyncIOScheduler] = None
        self._running = False
        self.chat_service = ChatService()
        self.queue_service = ChatQueueService(chat_service=self.chat_service)
    
    def start(self):
        """Start the scheduler with all background jobs."""
        if self._running:
            return
        
        if not settings.SCHEDULER_ENABLED:
            print("Scheduler is disabled")
            return
        
        self.scheduler = AsyncIOScheduler()
        
        # Memory decay job - runs by configured interval
        self.scheduler.add_job(
            self._job_decay_memories,
            IntervalTrigger(hours=settings.MEMORY_DECAY_INTERVAL_HOURS),
            id="memory_decay",
            name="Apply forgetting curve to memories",
            replace_existing=True
        )
        
        # Neglect check job - runs every hour
        self.scheduler.add_job(
            self._job_check_neglect,
            IntervalTrigger(hours=1),
            id="neglect_check",
            name="Check for neglected sessions",
            replace_existing=True
        )
        
        # Memory consolidation job - runs daily at midnight
        self.scheduler.add_job(
            self._job_consolidate_memories,
            IntervalTrigger(minutes=settings.MEMORY_CONSOLIDATION_INTERVAL_MINUTES),
            id="memory_consolidation",
            name="Consolidate memories daily",
            replace_existing=True
        )
        # Proactive story job
        self.scheduler.add_job(
            self._job_proactive_story,
            IntervalTrigger(minutes=settings.PROACTIVE_INTERVAL_MINUTES),
            id="proactive_story",
            name="Dispatch proactive story messages",
            replace_existing=True,
        )
        self.scheduler.add_job(
            self._job_enqueue_followup_responses,
            IntervalTrigger(minutes=max(2, settings.PROACTIVE_INTERVAL_MINUTES)),
            id="followup_responses",
            name="Enqueue follow-up responses for unanswered messages",
            replace_existing=True,
        )
        
        self.scheduler.start()
        self._running = True
        print("Scheduler started with jobs:")
        print(f"  - Memory decay (every {settings.MEMORY_DECAY_INTERVAL_HOURS} hours)")
        print("  - Neglect check (hourly)")
        print(f"  - Memory consolidation (every {settings.MEMORY_CONSOLIDATION_INTERVAL_MINUTES} minutes)")
        print(f"  - Proactive story (every {settings.PROACTIVE_INTERVAL_MINUTES} minutes)")
        print(f"  - Follow-up response queueing (every {max(2, settings.PROACTIVE_INTERVAL_MINUTES)} minutes)")
    
    def stop(self):
        """Stop the scheduler."""
        if self.scheduler and self._running:
            self.scheduler.shutdown()
            self._running = False
            print("Scheduler stopped")
    
    async def _job_decay_memories(self):
        """
        Apply Ebbinghaus forgetting curve decay to all memories.
        Runs at configured hour interval to update retention scores.
        """
        db: Session = SessionLocal()
        try:
            memory_service = MemoryService(db)
            
            # Get all unique user/persona pairs
            from sqlalchemy import distinct
            pairs = db.query(
                MemoryModel.user_id,
                MemoryModel.persona_id
            ).distinct().all()
            
            total_decayed = 0
            for user_id, persona_id in pairs:
                decayed = memory_service.decay_memories(user_id, persona_id)
                total_decayed += decayed
            
            # Clean up memories with very low retention
            deleted = db.query(MemoryModel).filter(
                MemoryModel.memory_type != "semantic",
                MemoryModel.retention_score < 0.05
            ).delete()
            db.commit()
            
            if total_decayed > 0 or deleted > 0:
                print(f"[Scheduler] Memory decay: {total_decayed} memories updated, {deleted} forgotten")
        except Exception as e:
            print(f"[Scheduler] Memory decay error: {e}")
        finally:
            db.close()
    
    async def _job_check_neglect(self):
        """
        Check for neglected sessions and apply cold violence mechanics.
        
        Warning stage: 72 hours without interaction
        Breakup stage: 168 hours (7 days) without interaction
        """
        db: Session = SessionLocal()
        try:
            now = datetime.now()
            
            # Find active sessions that might be neglected
            active_sessions = db.query(SessionModel).filter(
                SessionModel.status == "active"
            ).all()
            
            warning_count = 0
            breakup_count = 0
            
            for session in active_sessions:
                hours_since_interaction = (now - session.last_interaction).total_seconds() / 3600
                
                # Load persona config for thresholds
                persona_config = self._get_persona_config(session.persona_id)
                if not persona_config:
                    continue
                
                neglect_config = persona_config.get("mechanics", {}).get("neglect_threshold", {})
                warning_hours = neglect_config.get("warning_hours", 72)
                breakup_hours = neglect_config.get("breakup_hours", 168)
                breakup_msg = neglect_config.get("breakup_msg", "我们分手吧。")
                
                # Check for breakup threshold
                if hours_since_interaction >= breakup_hours:
                    session.status = "breakup"
                    
                    # Create breakup message
                    from app.models.models import MessageModel
                    breakup_message = MessageModel(
                        session_id=session.id,
                        role="ai",
                        content=breakup_msg,
                        created_at=now
                    )
                    db.add(breakup_message)
                    breakup_count += 1
                    
                # Check for warning threshold
                elif hours_since_interaction >= warning_hours and session.status != "warning":
                    session.status = "warning"
                    
                    # Create warning message
                    from app.models.models import MessageModel
                    warning_msg = self._generate_warning_message(session.persona_id, hours_since_interaction)
                    warning_message = MessageModel(
                        session_id=session.id,
                        role="ai",
                        content=warning_msg,
                        created_at=now
                    )
                    db.add(warning_message)
                    warning_count += 1
            
            db.commit()
            
            if warning_count > 0 or breakup_count > 0:
                print(f"[Scheduler] Neglect check: {warning_count} warnings, {breakup_count} breakups")
        except Exception as e:
            print(f"[Scheduler] Neglect check error: {e}")
        finally:
            db.close()
    
    async def _job_consolidate_memories(self):
        """
        Consolidate recent messages into long-term memories.
        Runs periodically for active sessions marked as dirty.
        """
        db: Session = SessionLocal()
        try:
            memory_service = MemoryService(db)

            dirty_sessions = (
                db.query(SessionModel.id)
                .filter(
                    SessionModel.status == "active",
                    SessionModel.memory_dirty == 1,
                )
                .all()
            )

            total_processed = 0
            for (session_id,) in dirty_sessions:
                result = await memory_service.consolidate_session_memories(int(session_id))
                total_processed += int(result.get("messages_processed", 0) or 0)

            if total_processed > 0:
                print(f"[Scheduler] Memory consolidation: {total_processed} messages processed")
        except Exception as e:
            print(f"[Scheduler] Memory consolidation error: {e}")
        finally:
            db.close()

    async def _job_proactive_story(self):
        """Send proactive stories to sessions that have been quiet."""
        root_db: Session = SessionLocal()
        try:
            active_sessions = (
                root_db.query(SessionModel)
                .filter(SessionModel.status == "active")
                .all()
            )
            session_ids = [session.id for session in active_sessions]
        finally:
            root_db.close()

        now = datetime.now()
        for session_id in session_ids:
            worker_db: Session = SessionLocal()
            try:
                session = (
                    worker_db.query(SessionModel)
                    .filter(SessionModel.id == session_id)
                    .first()
                )
                if not session:
                    continue

                last_event = session.last_proactive_at or session.last_interaction or session.created_at
                elapsed_minutes = (now - last_event).total_seconds() / 60
                if elapsed_minutes < settings.PROACTIVE_INTERVAL_MINUTES:
                    continue

                await self.queue_service.enqueue_proactive_story(
                    db=worker_db,
                    user_id=session.user_id,
                    persona_id=session.persona_id,
                    source="scheduler",
                    priority=150,
                )
            except Exception as exc:
                worker_db.rollback()
                print(f"[Scheduler] Proactive story error for session {session_id}: {exc}")
            finally:
                worker_db.close()

    async def _job_enqueue_followup_responses(self):
        """Create follow-up tasks to address unresolved user messages."""
        db: Session = SessionLocal()
        try:
            latest_subquery = (
                db.query(
                    MessageReviewEventModel.user_message_id.label("user_message_id"),
                    func.max(MessageReviewEventModel.id).label("latest_id"),
                )
                .group_by(MessageReviewEventModel.user_message_id)
                .subquery()
            )
            rows = (
                db.query(
                    MessageReviewEventModel.session_id,
                    MessageReviewEventModel.persona_id,
                    SessionModel.user_id,
                    MessageModel.content,
                )
                .join(
                    latest_subquery,
                    and_(
                        MessageReviewEventModel.id == latest_subquery.c.latest_id,
                        MessageReviewEventModel.user_message_id == latest_subquery.c.user_message_id,
                    ),
                )
                .join(SessionModel, SessionModel.id == MessageReviewEventModel.session_id)
                .join(MessageModel, MessageModel.id == MessageReviewEventModel.user_message_id)
                .filter(
                    MessageReviewEventModel.status == "unanswered",
                    SessionModel.status == "active",
                )
                .order_by(MessageReviewEventModel.created_at.asc())
                .limit(20)
                .all()
            )
            for row in rows:
                followup = f"Please follow up on my earlier question: {row.content}"
                await self.queue_service.enqueue_followup_response(
                    db=db,
                    user_id=row.user_id,
                    persona_id=row.persona_id,
                    message=followup,
                    source="scheduler_followup",
                    priority=110,
                )
        except Exception as exc:
            db.rollback()
            print(f"[Scheduler] Follow-up queueing error: {exc}")
        finally:
            db.close()
    
    def _get_persona_config(self, persona_id: str) -> Optional[dict]:
        """Load persona configuration from JSON file."""
        try:
            import json
            persona_path = f"data/personas/{persona_id}.json"
            with open(persona_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return None
    
    def _generate_warning_message(self, persona_id: str, hours: float) -> str:
        """Generate a warning message based on persona personality."""
        days = int(hours / 24)
        
        # Persona-specific warning messages
        warning_templates = {
            "natsuki": f"喂……你已经{days}天没理我了。是不是不想跟我说话了？哼，我才不在乎呢……（眼眶微红）",
            "yuki": f"……已经{days}天了。我还在等你。",
            "reika": f"距离我们上次聊天已经过去{days}天了。我很想念你。",
            "hana": f"呜呜，主人已经{days}天没有找我了！是不是不要hana了？",
            "mia": f"你已经{days}天没有出现了呢……我一直在等你，一直在……（眼神有些危险）"
        }
        
        return warning_templates.get(persona_id, f"已经{days}天没有联系了，你还好吗？")


# Global scheduler instance
scheduler_service = SchedulerService()
