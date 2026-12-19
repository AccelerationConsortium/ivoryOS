"""Tags on saved workflows, and the library page's tag filter (issue #91)."""
import pytest

from ivoryos.models import Script, ScriptTag, User, db
from ivoryos.script.tags import TAG_COLOURS, clean_tags, library_tags, set_tags, tag_colour, workflow_tags
from ivoryos.services.draft_service import post_script_for_user
from tests.conftest import session_draft_id

JSON = {'Accept': 'application/json'}


def _save(name, author='testuser', deck='demo_deck', tags=()):
    db.session.add(Script(name=name, author=author, deck=deck))
    db.session.flush()
    if tags:
        set_tags(name, list(tags))
    db.session.commit()


@pytest.fixture
def library(app, auth):
    """Four saved workflows: two tagged ``test``, one ``calibration``, one with both, one with none."""
    with app.app_context():
        _save('pump_test', tags=['test'])
        _save('stir_test', tags=['test', 'temp'])
        _save('calibrate_balance', tags=['calibration'])
        _save('calibrate_pump', tags=['calibration', 'test'])
        _save('untagged')
    return auth


def _listed(client, query=''):
    response = client.get(f'/ivoryos/library/{query}', headers=JSON)
    assert response.status_code == 200
    return sorted(response.get_json()['workflows'])


def _page(client, query=''):
    response = client.get(f'/ivoryos/library/{query}')
    assert response.status_code == 200
    return response.get_data(as_text=True)


# ---------------------------------------------------------------- cleaning tags

def test_clean_tags_trims_splits_and_drops_repeats_ignoring_case():
    assert clean_tags('  test,  Temp  run ,, TEST, temp run ') == ['test', 'Temp run']
    assert clean_tags(['a, b', ' c ']) == ['a', 'b', 'c']
    assert clean_tags(None) == [] and clean_tags('') == [] and clean_tags([]) == []


def test_clean_tags_rejects_a_tag_that_is_too_long():
    with pytest.raises(ValueError, match='at most 40'):
        clean_tags(['x' * 41])


def test_a_tag_keeps_one_colour():
    assert tag_colour('test') == tag_colour('Test') == tag_colour('test')
    assert {tag_colour(tag) for tag in ['test', 'temp', 'calibration', 'pump', 'a', 'b', 'c', 'd']} <= set(range(TAG_COLOURS))
    # the same hash as library_tags.js: (value * 31 + code point) % 2**32 over the lower-cased tag
    assert tag_colour('ab') == (97 * 31 + 98) % TAG_COLOURS


# ---------------------------------------------------------------- storing tags

def test_set_tags_replaces_the_tags_and_reuses_the_library_spelling(app, init_database):
    with app.app_context():
        _save('one', tags=['test'])
        _save('two')
        assert set_tags('two', ['Test', 'Calibration']) == ['Calibration', 'test']
        db.session.commit()
        assert workflow_tags('two') == ['Calibration', 'test']
        assert library_tags() == [('Calibration', 1), ('test', 2)]

        # a workflow alone with a tag can change its capitals
        set_tags('two', ['calibration'])
        db.session.commit()
        assert workflow_tags('two') == ['calibration']
        assert workflow_tags(None) == [] and workflow_tags('no_such_workflow') == []


# ---------------------------------------------------------------- the tags endpoint

def test_put_and_get_a_workflows_tags(app, library):
    response = library.put('/ivoryos/library/untagged/tags', json={'tags': ['temp', ' TEMP ', 'Scratch work']})
    assert response.status_code == 200
    assert response.get_json() == {'success': True, 'tags': ['Scratch work', 'temp']}

    response = library.get('/ivoryos/library/untagged/tags')
    assert response.get_json() == {'success': True, 'tags': ['Scratch work', 'temp']}

    # a comma-separated string works too, and an empty list clears them
    assert library.put('/ivoryos/library/untagged/tags', json={'tags': 'a, b'}).get_json()['tags'] == ['a', 'b']
    assert library.put('/ivoryos/library/untagged/tags', json={'tags': []}).get_json()['tags'] == []
    with app.app_context():
        assert workflow_tags('untagged') == []


def test_tags_endpoint_errors(app, library):
    missing = library.put('/ivoryos/library/no_such_workflow/tags', json={'tags': ['x']})
    assert missing.status_code == 404 and missing.get_json()['success'] is False

    too_long = library.put('/ivoryos/library/untagged/tags', json={'tags': ['x' * 41]})
    assert too_long.status_code == 400 and 'at most 40' in too_long.get_json()['error']

    with app.app_context():
        _save('someone_elses', author='someone_else', tags=['theirs'])
    refused = library.put('/ivoryos/library/someone_elses/tags', json={'tags': []})
    assert refused.status_code == 403
    with app.app_context():
        assert workflow_tags('someone_elses') == ['theirs']


def test_deleting_a_workflow_deletes_its_tags(app, library):
    assert library.delete('/ivoryos/library/stir_test').get_json() == {'success': True}
    with app.app_context():
        assert db.session.query(ScriptTag).filter_by(script_name='stir_test').count() == 0
        assert dict(library_tags()) == {'calibration': 2, 'test': 2}


# ---------------------------------------------------------------- filtering the list

def test_json_list_filters_by_tags_given_in_the_request(library):
    assert _listed(library) == ['calibrate_balance', 'calibrate_pump', 'pump_test', 'stir_test', 'untagged']
    assert _listed(library, '?tag=calibration') == ['calibrate_balance', 'calibrate_pump']
    # any of the tags
    assert _listed(library, '?tag=calibration&tag=temp') == ['calibrate_balance', 'calibrate_pump', 'stir_test']
    assert _listed(library, '?hide_tag=test') == ['calibrate_balance', 'untagged']
    # hiding wins: calibrate_pump is also tagged test
    assert _listed(library, '?tag=calibration&hide_tag=test') == ['calibrate_balance']
    # a tag nobody carries matches nothing, and filtering combines with the search
    assert _listed(library, '?tag=nobody_has_this') == []
    assert _listed(library, '?keyword=pump&hide_tag=calibration') == ['pump_test']


def test_page_lists_tags_with_counts_and_marks_each_row(library):
    body = _page(library)
    assert 'Tags:' in body and 'All' in body
    for tag in ('calibration', 'temp', 'test'):
        assert f'>{tag}</span>' in body  # in the Tags menu
        assert f'>{tag}</a>' in body  # under a workflow's name
    assert 'title="3 workflows">3<' in body  # test
    assert 'Edit the tags of pump_test' in body
    assert 'Add a tag to untagged' in body


def test_hidden_tags_are_remembered_for_the_user(app, library):
    body = _page(library, '?hide_tag=test&hide_tag=temp')
    assert 'pump_test' not in body and 'stir_test' not in body and 'calibrate_pump' not in body
    assert 'Hiding' in body and '3 workflows hidden' in body
    with app.app_context():
        assert db.session.get(User, 'testuser').settings['library_tag_filter'] == {'show': [], 'hide': ['test', 'temp']}

    # the next visit, from the navigation bar or a sort link, keeps them hidden
    body = _page(library, '?sort_by=name&order=asc')
    assert 'calibrate_balance' in body and 'untagged' in body
    assert 'pump_test' not in body and 'stir_test' not in body

    # a JSON client is not affected by what the user hid in the browser
    assert 'pump_test' in _listed(library)

    # tag= with nothing clears the filter
    body = _page(library, '?tag=')
    assert 'pump_test' in body and 'Hiding' not in body
    assert 'pump_test' in _page(library)


def test_tag_filter_links_toggle_and_keep_the_other_arguments(library):
    body = _page(library, '?keyword=pump&tag=calibration')
    assert 'calibrate_pump' in body and 'pump_test' not in body
    assert 'Showing workflows tagged' in body
    # Only on the active tag turns it off; Hide on it moves it to the hidden list
    assert 'href="/ivoryos/library/?keyword=pump&amp;tag="' in body
    assert 'href="/ivoryos/library/?keyword=pump&amp;tag=&amp;hide_tag=calibration"' in body
    # adding another tag to show
    assert 'href="/ivoryos/library/?keyword=pump&amp;tag=calibration&amp;tag=test"' in body


def test_a_remembered_tag_no_workflow_has_any_more_is_dropped(app, library):
    _page(library, '?tag=temp')
    library.put('/ivoryos/library/stir_test/tags', json={'tags': ['test']})
    body = _page(library)
    # temp is gone, so the page is not filtered down to nothing
    assert 'pump_test' in body and 'calibrate_balance' in body
    assert 'Showing workflows tagged' not in body


def test_customizing_the_logo_keeps_the_tag_filter(app, library, tmp_path, monkeypatch):
    import io
    monkeypatch.setattr(app, 'static_folder', str(tmp_path))  # the logo is saved under it
    _page(library, '?hide_tag=test')
    library.post('/ivoryos/customize-logo', data={'mode': 'add', 'logo': (io.BytesIO(b'png'), 'logo.png')},
                 content_type='multipart/form-data')
    with app.app_context():
        settings = db.session.get(User, 'testuser').settings
        assert settings['logo_mode'] == 'add'
        assert settings['library_tag_filter'] == {'show': [], 'hide': ['test']}


# ---------------------------------------------------------------- save as

def _draft(client, name=None):
    draft = Script(author='testuser', deck='demo_deck', name=name)
    with client.application.app_context():
        post_script_for_user('testuser', draft, draft_id=session_draft_id(client))


def test_save_as_sets_the_tags_typed_in_the_dialog(app, auth):
    _draft(auth)
    response = auth.post('/ivoryos/library/', data={'run_name': 'saved', 'tags': 'test,  Temp, '}, headers=JSON)
    assert response.get_json()['success'] is True
    with app.app_context():
        assert workflow_tags('saved') == ['Temp', 'test']


def test_save_as_without_a_tags_field_keeps_the_tags(app, auth):
    with app.app_context():
        _save('saved', tags=['keep'])
    _draft(auth, name='saved')
    response = auth.post('/ivoryos/library/', data={'run_name': 'saved'}, headers=JSON)
    assert response.get_json()['success'] is True
    with app.app_context():
        assert workflow_tags('saved') == ['keep']


def test_save_as_with_a_tag_too_long_saves_nothing(app, auth):
    _draft(auth)
    response = auth.post('/ivoryos/library/', data={'run_name': 'saved', 'tags': 'x' * 41}, headers=JSON)
    assert response.get_json()['success'] is False
    with app.app_context():
        assert db.session.get(Script, 'saved') is None


def test_save_as_dialog_starts_from_the_saved_workflows_tags(app, auth):
    with app.app_context():
        _save('tagged_source', tags=['test', 'calibration'])
    auth.get('/ivoryos/library/tagged_source')  # opens it in the designer
    body = auth.get('/ivoryos/draft').get_data(as_text=True)
    assert 'name="tags" id="saveas_tags"' in body
    assert 'value="calibration, test"' in body
