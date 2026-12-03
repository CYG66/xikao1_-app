from unittest.mock import patch
import pytest
from app.agent_service import RobotAgentService
from app.creative_projects import CreativeProjectStore


@pytest.mark.parametrize('message,expected',[
    ('实际宽度3米、高度2米',['宽度3米','高度2米']),
    ('宽3米，高2米',['宽度3米','高度2米']),
    ('宽300厘米，高200厘米',['宽度3米','高度2米']),
    ('坐标单位为毫米',['坐标单位为毫米']),
])
def test_followup_reply_uses_user_labels_and_preserves_structured_data(tmp_path,message,expected):
    store=CreativeProjectStore(tmp_path/'projects.json')
    project=store.create('矩形','画一个矩形',requirements={'shape':'矩形'},missing_parameters=['dimensions'])
    service=RobotAgentService(restore_pending_actions=False)
    with patch('app.agent_service.get_creative_project_store',return_value=store):
        result=service._apply_design_requirement_followup(message,{'mode':'advanced','selected_project_id':project['id']})
    assert result
    for phrase in expected:assert phrase in result['message']
    assert 'width_m' not in result['message'] and 'height_m' not in result['message']
    assert 'units=' not in result['message']
    assert message in result['requirements']['source_followups']
    if result['requirements'].get('dimensions'):
        assert result['requirements']['dimensions']['width_m']==3
        assert result['requirements']['dimensions']['height_m']==2
