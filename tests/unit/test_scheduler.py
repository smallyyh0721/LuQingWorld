"""
Unit tests for scheduler service.
"""
import pytest
from unittest.mock import Mock, patch, MagicMock
from datetime import datetime, timedelta

from app.services.scheduler import SchedulerService


class TestSchedulerService:
    """Unit tests for SchedulerService."""
    
    def test_scheduler_initialization(self):
        """Test scheduler initializes correctly."""
        scheduler = SchedulerService()
        assert scheduler.scheduler is None
        assert scheduler._running is False
    
    def test_start_when_disabled(self):
        """Test scheduler doesn't start when disabled."""
        scheduler = SchedulerService()
        
        with patch('app.services.scheduler.settings') as mock_settings:
            mock_settings.SCHEDULER_ENABLED = False
            scheduler.start()
            assert scheduler._running is False
    
    def test_generate_warning_message_natsuki(self):
        """Test warning message generation for Natsuki."""
        scheduler = SchedulerService()
        hours = 72  # 3 days
        message = scheduler._generate_warning_message("natsuki", hours)
        
        assert "3" in message  # Should mention 3 days
        assert "笨蛋" in message or "哼" in message  # Tsundere tone
    
    def test_generate_warning_message_yuki(self):
        """Test warning message generation for Yuki."""
        scheduler = SchedulerService()
        hours = 96  # 4 days
        message = scheduler._generate_warning_message("yuki", hours)
        
        assert "4" in message
        assert "……" in message  # Quiet personality
    
    def test_generate_warning_message_mia(self):
        """Test warning message generation for Mia (yandere)."""
        scheduler = SchedulerService()
        hours = 120  # 5 days
        message = scheduler._generate_warning_message("mia", hours)
        
        assert "5" in message
        # Yandere tone should be present
        assert "等你" in message
    
    def test_generate_warning_message_unknown_persona(self):
        """Test warning message for unknown persona uses default."""
        scheduler = SchedulerService()
        hours = 48
        message = scheduler._generate_warning_message("unknown_persona", hours)
        
        assert "2" in message  # 2 days
        assert "没有联系" in message
    
    def test_get_persona_config_valid(self):
        """Test loading valid persona config."""
        scheduler = SchedulerService()
        config = scheduler._get_persona_config("luqing")

        assert config is not None
        assert config["persona_id"] == "luqing"
        assert "mechanics" in config
    
    def test_get_persona_config_invalid(self):
        """Test loading invalid persona config returns None."""
        scheduler = SchedulerService()
        config = scheduler._get_persona_config("nonexistent_persona")
        
        assert config is None
    
    def test_stop_when_not_running(self):
        """Test stopping scheduler when not running does nothing."""
        scheduler = SchedulerService()
        # Should not raise any errors
        scheduler.stop()
        assert scheduler._running is False

    def test_start_uses_configured_memory_decay_interval(self):
        """Test memory decay trigger uses MEMORY_DECAY_INTERVAL_HOURS config."""
        scheduler = SchedulerService()

        with patch("app.services.scheduler.settings") as mock_settings, patch("app.services.scheduler.AsyncIOScheduler") as mock_async_scheduler:
            mock_settings.SCHEDULER_ENABLED = True
            mock_settings.MEMORY_DECAY_INTERVAL_HOURS = 6
            mock_settings.MEMORY_CONSOLIDATION_INTERVAL_MINUTES = 10
            mock_settings.PROACTIVE_INTERVAL_MINUTES = 7
            fake_scheduler = MagicMock()
            mock_async_scheduler.return_value = fake_scheduler

            scheduler.start()

            assert fake_scheduler.add_job.call_count >= 1
            first_trigger = fake_scheduler.add_job.call_args_list[0].args[1]
            assert first_trigger.interval.total_seconds() == 6 * 3600
    
    @pytest.mark.asyncio
    async def test_job_decay_memories_empty_db(self):
        """Test memory decay job with no memories."""
        scheduler = SchedulerService()
        
        with patch('app.services.scheduler.SessionLocal') as mock_session:
            mock_db = MagicMock()
            mock_session.return_value = mock_db
            mock_db.query.return_value.distinct.return_value.all.return_value = []
            
            await scheduler._job_decay_memories()
            
            # Should complete without errors
            mock_db.close.assert_called_once()
    
    @pytest.mark.asyncio
    async def test_job_check_neglect_no_sessions(self):
        """Test neglect check with no active sessions."""
        scheduler = SchedulerService()
        
        with patch('app.services.scheduler.SessionLocal') as mock_session:
            mock_db = MagicMock()
            mock_session.return_value = mock_db
            mock_db.query.return_value.filter.return_value.all.return_value = []
            
            await scheduler._job_check_neglect()
            
            # Should complete without errors
            mock_db.close.assert_called_once()
