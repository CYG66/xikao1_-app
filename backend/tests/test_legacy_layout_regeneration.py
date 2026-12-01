from copy import deepcopy
from unittest.mock import patch
import pytest
import app.agent_service as module
from app.agent_service import RobotAgentService
from app.agent_skills import drawing_template_geometries,preview_paths,score_design_variant
from app.creative_projects import CreativeProjectStore
from app.cad_candidate_state import candidate_is_accepted
from app.agent_skills import validate_template_layout


@pytest.mark.parametrize('scenario',['save','generation_failure','storage_failure','explicit_invalid_base'])
def test_layout_rebuild_uses_requirements_without_promoting_unaccepted_geometry(tmp_path,scenario):
    store=CreativeProjectStore(tmp_path/'projects.json')
    project=store.create('courts','规划两个标准篮球场',
        {'shape':'basketball','quantity':2,'dimensions':{'width_m':28,'height_m':15},'printer':'center'}, {}, [])
    single=drawing_template_geometries({'template':'basketball','width_m':28,'height_m':15})
    old=store.add_variant(project['id'],'legacy',single,'legacy',score_design_variant(single),preview_paths({'lines':single}))
    assert not candidate_is_accepted(old)
    store.begin_design_iteration(project['id'],old['id'])
    before=deepcopy(store.get(project['id']))
    service=RobotAgentService(restore_pending_actions=False)
    route={'name':'drawing_design','operation':'modify','decision_source':'drawing_layout_followup',
           'selected_project_id':project['id']}
    if scenario=='explicit_invalid_base':route['selected_variant_id']=old['id']
    with patch.object(module,'get_creative_project_store',return_value=store):
        if scenario=='generation_failure':
            with patch.object(service,'generate_project_candidate',return_value={'ok':False,'message':'injected plan rejection'}):
                result=service._apply_drawing_layout_followup('长边并排，间距预留一个停车位大小',route)
        elif scenario=='storage_failure':
            with patch.object(store,'add_variant',side_effect=OSError('injected write failure')):
                result=service._apply_drawing_layout_followup('长边并排，间距预留一个停车位大小',route)
        else:result=service._apply_drawing_layout_followup('长边并排，间距预留一个停车位大小',route)
    after=CreativeProjectStore(store.path).get(project['id'])
    assert after['variants'][0]==before['variants'][0]
    assert not candidate_is_accepted(after['variants'][0])
    assert after['requirements']['shape']=='basketball' and after['requirements']['quantity']==2
    if scenario=='save':
        assert result['ok'],result
        assert len(after['variants'])==2
        fresh=after['variants'][-1]
        assert candidate_is_accepted(fresh)
        assert len(fresh['geometries'])==38
        measured=validate_template_layout(fresh['geometries'],arrangement='long_side_adjacent',spacing_m=2.5)
        assert measured['ok'],measured
        assert after['requirements']['spacing_m']==2.5
    else:
        assert not result['ok'],result
        assert len(after['variants'])==1
        if scenario=='explicit_invalid_base':assert after==before
        else:
            assert result['requirements_saved'] is True
            assert after['requirements']['spacing_m']==2.5
