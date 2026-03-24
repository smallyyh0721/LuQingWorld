"""
Integration tests for built-in web UI.
"""
from fastapi.testclient import TestClient


def test_web_home_serves_chat_ui():
    from app.main import app

    with TestClient(app) as client:
        response = client.get("/debug")
        assert response.status_code == 200
        assert "Project Eve" in response.text
        assert "Chat directly with your AI girl" in response.text
        assert "/web-assets/chat.js" in response.text
        assert 'data-scenario="private_photo"' in response.text
        assert 'data-scenario="travel"' in response.text
        assert 'data-scenario="cooking"' in response.text
        assert 'id="privateStyleSelect"' in response.text
        assert 'id="userQueueDebug"' in response.text
        assert 'id="aiQueueDebug"' in response.text
        assert 'option value="home"' in response.text
        assert 'option value="night"' in response.text
        assert 'option value="cafe"' in response.text
        assert 'option value="boyfriend_shirt"' in response.text
        assert 'option value="office_lady"' in response.text
        assert 'option value="sailor_uniform"' in response.text
        assert 'option value="maid_cosplay"' in response.text
        assert 'option value="cheerleader"' in response.text
        assert 'option value="lingerie_robe"' in response.text
        assert 'option value="gym_after"' in response.text
        assert 'option value="wet_shirt"' in response.text
        assert 'option value="stockings_heels"' in response.text
        assert 'option value="late_night_sofa"' in response.text
