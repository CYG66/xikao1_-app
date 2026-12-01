from copy import deepcopy
import pytest
from app.incremental_cad import edit_candidate_geometries


@pytest.mark.parametrize('value,tags,expected', [
    ('ignored', [{'path_semantic':'SKIP'}, {'path_semantic':'IGNORE'}, {'role':'ignored'}, {'path_semantic':'DRAW'}], [1,2,3]),
    ('reference', [{'path_semantic':'AUXILIARY'}, {'path_semantic':'TRAVEL'}, {'role':'annotation','path_semantic':'AUXILIARY'}, {'path_semantic':'DRAW'}], [1,2]),
    ('annotation', [{'role':'annotation','path_semantic':'AUXILIARY'}, {'path_semantic':'ANNOTATION'}, {'path_semantic':'AUXILIARY'}, {'role':'reference'}], [1,2]),
    ('printing', [{'path_semantic':'DRAW'}, {'role':'printing'}, {'path_semantic':'SKIP'}, {'path_semantic':'AUXILIARY'}], [1,2]),
])
def test_import_roles_and_legacy_tags_bind_only_expected_entities(value,tags,expected):
    source=[{'id':i,'type':'circle','template_instance':i,'center':{'x':i*1000,'y':0},'radius':100,**tag}
            for i,tag in enumerate(tags,1)]
    before=deepcopy(source)
    edit={'operation':'translate','dx_mm':100,'dy_mm':0,
          'selector':{'kind':'attribute','attribute':'semantic','value':value}}
    result,error=edit_candidate_geometries(source,edit)
    assert error is None,error
    changed=[g['id'] for g,old in zip(result,source) if g!=old]
    assert changed==expected
    assert source==before


def test_missing_semantic_target_rejects_without_mutation():
    source=[{'id':1,'type':'circle','template_instance':1,'center':{'x':0,'y':0},'radius':100,'path_semantic':'DRAW'}]
    before=deepcopy(source)
    result,error=edit_candidate_geometries(source,{'operation':'translate','dx_mm':100,'dy_mm':0,
        'selector':{'kind':'attribute','attribute':'semantic','value':'ignored'}})
    assert result is None and error and source==before
