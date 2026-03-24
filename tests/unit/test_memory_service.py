"""
Unit tests for MemoryService.
"""
import pytest
from unittest.mock import AsyncMock, Mock
from datetime import datetime, timedelta
import math

from app.models.models import MemoryModel, MessageModel, SessionModel, UserModel


class TestMemoryService:
    """Tests for MemoryService class."""
    
    def test_calculate_retention_fresh_memory(self):
        """Test retention calculation for fresh memory."""
        from app.services.memory_service import MemoryService
        
        # Mock memory that was just accessed
        memory = Mock()
        memory.last_accessed = datetime.now()
        memory.stability = 1.0
        memory.retention_score = 1.0
        
        db = Mock()
        service = MemoryService(db)
        retention = service.calculate_retention(memory)
        
        # Fresh memory should have high retention
        assert retention > 0.9
    
    def test_calculate_retention_old_memory(self):
        """Test retention calculation for old memory."""
        from app.services.memory_service import MemoryService
        
        # Mock memory accessed 2 days ago
        memory = Mock()
        memory.last_accessed = datetime.now() - timedelta(days=2)
        memory.stability = 1.0
        memory.retention_score = 0.5
        
        db = Mock()
        service = MemoryService(db)
        retention = service.calculate_retention(memory)
        
        # After 2 days with stability 1, retention should be ~0.135
        expected = math.exp(-2 / 1.0)
        assert abs(retention - expected) < 0.01
    
    def test_calculate_retention_with_high_stability(self):
        """Test that higher stability leads to slower decay."""
        from app.services.memory_service import MemoryService
        
        # Memory accessed 1 day ago with high stability
        memory_high = Mock()
        memory_high.last_accessed = datetime.now() - timedelta(days=1)
        memory_high.stability = 10.0
        memory_high.retention_score = 1.0
        
        # Memory accessed 1 day ago with low stability
        memory_low = Mock()
        memory_low.last_accessed = datetime.now() - timedelta(days=1)
        memory_low.stability = 1.0
        memory_low.retention_score = 1.0
        
        db = Mock()
        service = MemoryService(db)
        
        retention_high = service.calculate_retention(memory_high)
        retention_low = service.calculate_retention(memory_low)
        
        # Higher stability should retain more
        assert retention_high > retention_low
    
    def test_forgetting_curve_formula(self):
        """Test the Ebbinghaus forgetting curve formula: R = e^(-t/S)"""
        from app.services.memory_service import MemoryService
        
        db = Mock()
        service = MemoryService(db)
        
        # Test various time/stability combinations
        test_cases = [
            (0, 1.0, 1.0),      # t=0: R = e^0 = 1.0
            (1, 1.0, 0.368),    # t=1, S=1: R ≈ 0.368
            (2, 1.0, 0.135),    # t=2, S=1: R ≈ 0.135
            (1, 2.0, 0.607),    # t=1, S=2: R ≈ 0.607
        ]
        
        for days, stability, expected in test_cases:
            memory = Mock()
            memory.last_accessed = datetime.now() - timedelta(days=days)
            memory.stability = stability
            memory.retention_score = 1.0
            
            retention = service.calculate_retention(memory)
            assert abs(retention - expected) < 0.01, f"Failed for t={days}, S={stability}"

    def test_semantic_memory_does_not_decay(self):
        from app.services.memory_service import MemoryService

        memory = Mock()
        memory.memory_type = "semantic"
        memory.last_accessed = datetime.now() - timedelta(days=100)
        memory.stability = 30.0
        memory.retention_score = 1.0

        service = MemoryService(Mock())
        retention = service.calculate_retention(memory)

        assert retention >= 0.95

    @pytest.mark.asyncio
    async def test_consolidate_session_memories_creates_structured_memory(self, test_db):
        from app.services.memory_service import MemoryService

        user = UserModel(user_id="memory_user", name="MemoryUser")
        test_db.add(user)
        test_db.commit()

        session = SessionModel(
            user_id="memory_user",
            persona_id="luqing",
            affection=50.0,
            status="active",
            message_count=0,
            memory_dirty=1,
        )
        test_db.add(session)
        test_db.commit()
        test_db.refresh(session)

        for idx in range(12):
            role = "user" if idx % 2 == 0 else "ai"
            content = "我叫小明，我住在静安区，最近总在加班。" if idx == 0 else f"message {idx}"
            test_db.add(
                MessageModel(
                    session_id=session.id,
                    role=role,
                    content=content,
                )
            )
        test_db.commit()

        service = MemoryService(test_db)
        service.llm_engine.consolidate_memory_window = AsyncMock(
            return_value={
                "summary": "最近用户多次聊到住在静安区、工作节奏很忙，还提到连续加班带来的疲惫感，整段对话更偏向日常陪伴和情绪安抚。",
                "facts": [
                    {
                        "key": "user.profile.name",
                        "content": "名字是小明",
                        "importance": 0.9,
                    },
                    {
                        "key": "user.profile.location",
                        "content": "住在静安区",
                        "importance": 0.8,
                    },
                ],
                "trigger_tags": ["静安区", "加班", "疲惫"],
                "reflective_summary": "",
            }
        )

        result = await service.consolidate_session_memories(session.id)

        assert result["status"] == "ok"
        assert result["messages_processed"] == 12
        assert result["semantic_count"] == 2
        assert result["episodic_created"] == 1

        refreshed = test_db.query(SessionModel).filter(SessionModel.id == session.id).first()
        assert refreshed is not None
        assert refreshed.memory_dirty == 0
        assert refreshed.memory_cursor_message_id is not None

        memories = (
            test_db.query(MemoryModel)
            .filter(
                MemoryModel.user_id == "memory_user",
                MemoryModel.persona_id == "luqing",
            )
            .all()
        )
        assert any(memory.memory_type == "episodic" for memory in memories)
        assert any(memory.memory_type == "semantic" and memory.memory_key == "user.profile.name" for memory in memories)
