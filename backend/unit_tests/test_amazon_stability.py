import pytest
from scripts.amazon_stability import summarize


def sample(ident='a',status='succeeded',error=None,sha='one'):
    count=1 if status=='succeeded' else 0
    return dict(id=ident,status=status,error_code=error,image_count=count,elapsed_seconds=2,
        images=[dict(sha256=sha)] if count else [],
        parser_metadata=dict(images=[dict(identity='/images/I/a.jpg',region='gallery')] if count else []))


def test_retries_never_hide_dead_inputs_and_cdn_changes_need_review():
    manifest=[dict(id='a',url='https://amazon.com/dp/a'),dict(id='b',url='https://amazon.com/dp/b')]
    reports=[dict(created_at=str(i),cases=[sample(sha=str(i)),sample('b','failed','NOT_FOUND')]) for i in range(3)]
    result=summarize(manifest,reports)
    assert result['counts']['runs']==6 and result['all_inputs_usable_rate']==50
    assert result['failures']=={'NOT_FOUND':3}
    assert result['counts']['cases_with_complete_gallery_every_run']==1
    assert result['cdn_changed_cases']==['a']
    assert result['coverage_complete'] and not result['formal_acceptance']


def test_repeated_report_does_not_inflate_rounds():
    report=dict(created_at='one',cases=[sample()])
    result=summarize([dict(id='a',url='u')],[report,report,report])
    assert result['counts']['runs']==1 and not result['coverage_complete']


def test_duplicate_case_in_round_is_rejected():
    with pytest.raises(ValueError,match='Duplicate'):
        summarize([dict(id='a',url='u')],[dict(created_at='one',cases=[sample(),sample()])])


def test_cached_results_are_not_counted_as_fresh_downloads():
    cached=sample('b');cached['parser_metadata']['stages']=[{'stage':'cache'}]
    result=summarize([dict(id='a',url='a'),dict(id='b',url='b')],[dict(created_at='one',cases=[sample(),cached])])
    assert result['counts']['cached_runs']==1
    assert result['counts']['downloaded_images']==1 and result['counts']['served_images']==2


def test_incomplete_download_is_reported_separately_from_cdn_content_changes():
    first=sample();first['images'].append(dict(sha256='two'));first['image_count']=2
    first['parser_metadata']['images'].append(dict(identity='/images/I/b.jpg',region='gallery'))
    partial=sample();partial.update(status='partial_failed',error_code='NETWORK_TIMEOUT')
    result=summarize([dict(id='a',url='a')],[dict(created_at='one',cases=[first]),dict(created_at='two',cases=[partial])])
    assert result['partial_failures']=={'NETWORK_TIMEOUT':1}
    assert result['incomplete_cases']==['a']
    assert result['cdn_changed_cases']==[]
    assert result['counts']['usable_runs']==2 and result['counts']['complete_runs']==1
