from flask import Blueprint, redirect, url_for, flash, request, render_template, session, current_app, jsonify
from flask_login import login_required, current_user

from ivoryos.models import db, User
from ivoryos.script import Script, ScriptRenderer
from ivoryos.script.compatibility import current_reference, script_issue_summary
from ivoryos.script.tags import (clean_tags, delete_tags, library_tags, set_tags, tag_colour, tagged_with,
                                 tags_by_workflow, workflow_tags)
from ivoryos.services.draft_service import get_script_file, post_script_file

library = Blueprint('library', __name__, template_folder='templates')

#: where a user's last tag filter on the library page is kept, in their settings
TAG_FILTER_SETTING = "library_tag_filter"
#: the library page's own arguments a tag filter link keeps; the page number starts over
_KEPT_ARGS = ("keyword", "deck_name", "sort_by", "order", "per_page")


# the save-as dialog in the designer starts from the saved workflow's tags
library.add_app_template_global(workflow_tags, "workflow_tags")


@library.route("/<string:script_name>", methods=["GET", "POST", "DELETE"])
@login_required
def workflow_script(script_name:str):
    """
    .. :quickref: Workflow Script Database; get, post, delete a workflow script

    .. http:get:: /library/<string:script_name>

    :param script_name: script name
    :type script_name: str
    :status 302: redirect to :http:get:`/ivoryos/draft`

    .. http:post:: /library/<string:script_name>

    :param script_name: script name
    :type script_name: str
    :status 200: json response with success status

    .. http:delete:: /library/<string:script_name>

    :param script_name: script name
    :type script_name: str
    :status 302: redirect to :http:get:`/ivoryos/draft`

    """
    row = db.session.get(Script, script_name)
    if request.method == "DELETE":
        if not row:
            return jsonify(success=False)
        delete_tags(script_name)
        db.session.delete(row)
        db.session.commit()
        return jsonify(success=True)
    if request.method == "GET":
        if not row:
            return jsonify(success=False)
        script = Script(**row.as_dict())
        # another workflow: its history starts here, and undo never goes back to the one before
        post_script_file(script, label=f"Open “{script_name}”", new_history=True)
        pseudo_name = session.get("pseudo_deck", "")
        off_line = current_app.config["OFF_LINE"]
        if off_line and pseudo_name and not script.deck == pseudo_name:
            flash(f"Choose the deck with name {script.deck}")
        if request.accept_mimetypes.best_match(['application/json', 'text/html']) == 'application/json':
            return jsonify({
                "script": script.as_dict(),
                "python_script": ScriptRenderer(script).compile(),
            })
        return redirect(url_for('design.experiment_builder'))
    if request.method == "POST":
        status = publish()
        return jsonify(status)
    return None


def publish():
    script = get_script_file()

    if script.author is None:
        script.author = current_user.get_id()
    if not script.name or not script.deck:
        return {"success": False, "error": "Deck cannot be empty, try to re-submit deck configuration on the left panel"}
    row = db.session.get(Script, script.name)
    if row and row.status == "finalized":
        return {"success": False, "error": "This is a protected script, use save as to rename."}

    elif row and current_user.get_id() != row.author:
        return {"success": False, "error": "You are not the author, use save as to rename."}
    else:
        db.session.merge(script)
        db.session.commit()
        return {"success": True, "message": "Script published successfully"}


@library.route("/<string:script_name>/tags", methods=["GET", "PUT"])
@login_required
def workflow_script_tags(script_name: str):
    """
    .. :quickref: Workflow Script Database; get or set a workflow's tags

    .. http:get:: /library/<string:script_name>/tags

    :param script_name: script name
    :type script_name: str
    :status 200: json response ``{"success": true, "tags": [...]}``
    :status 404: no saved workflow has that name

    .. http:put:: /library/<string:script_name>/tags

    Replace the workflow's tags. Only its author or the admin can change them. A tag that other
    workflows carry under other capitals takes their spelling.

    :param script_name: script name
    :type script_name: str
    :<json tags: the tags, as a list or as one comma-separated string
    :status 200: json response with success status and the tags as stored
    :status 400: a tag is too long
    :status 403: the user is not the workflow's author or the admin
    :status 404: no saved workflow has that name
    """
    row = db.session.get(Script, script_name)
    if not row:
        return jsonify(success=False, error=f"There is no saved workflow named “{script_name}”."), 404
    if request.method == "GET":
        return jsonify(success=True, tags=workflow_tags(script_name))
    if not _can_change(row):
        return jsonify(success=False, error="Only the workflow's author or the admin can change its tags."), 403
    data = request.get_json(silent=True) or {}
    try:
        tags = set_tags(script_name, data.get("tags"))
    except ValueError as e:
        db.session.rollback()
        return jsonify(success=False, error=str(e)), 400
    db.session.commit()
    return jsonify(success=True, tags=tags)


def _can_change(row) -> bool:
    """Whether the logged-in user may change this saved workflow's tags: its author or the admin,
    the same people the library lets delete it."""
    username = current_user.get_id()
    return username == "admin" or username == row.author


@library.get("/", strict_slashes=False)
@login_required
def load_from_database():
    """
    .. :quickref: Script Database; database page

    backend control through http requests

    .. http:get:: /library

    :query keyword: only workflows whose name contains it
    :query deck_name: only workflows saved for this deck, or ``ALL``
    :query tag: only workflows with any of these tags; repeat it for more than one
    :query hide_tag: leave out workflows with any of these tags; repeat it for more than one.
        A workflow with a tag of each kind is left out.

    In the browser, a page opened with neither ``tag`` nor ``hide_tag`` keeps the tag filter the
    user chose last, and ``?tag=`` clears it. A JSON request is filtered by its own arguments only.

    """
    session.pop('edit_action', None)  # reset cache
    wants_json = request.accept_mimetypes.best_match(['application/json', 'text/html']) == 'application/json'
    query = Script.query
    search_term = request.args.get("keyword", None)
    deck_name = request.args.get("deck_name", "ALL")

    if search_term:
        query = query.filter(Script.name.like(f'%{search_term}%'))

    # always get full deck list
    temp = Script.query.with_entities(Script.deck).distinct().all()
    deck_list = ["ALL"] + [i[0] for i in temp]

    if deck_name and deck_name != "ALL":
        query = query.filter(Script.deck == deck_name)

    tag_counts = library_tags()
    show, hide = _tag_filter(tag_counts, wants_json)
    if show:
        query = query.filter(Script.name.in_(tagged_with(show)))
    hidden_count = 0
    if hide:
        if not wants_json:
            hidden_count = query.filter(Script.name.in_(tagged_with(hide))).count()
        query = query.filter(Script.name.notin_(tagged_with(hide)))

    sort_by = request.args.get('sort_by', 'modified')
    order = request.args.get('order', 'desc')

    sort_mapping = {
        'name': Script.name,
        'deck': Script.deck,
        'status': Script.status,
        'created': Script.time_created,
        'modified': Script.last_modified,
        'author': Script.author,
        'registered': Script.registered
    }

    sort_column = sort_mapping.get(sort_by, Script.last_modified)

    if order == 'asc':
        query = query.order_by(sort_column.asc())
    else:
        query = query.order_by(sort_column.desc())

    page = request.args.get('page', default=1, type=int)
    per_page = request.args.get('per_page', default=10, type=int)
    if per_page not in [10, 20, 50]:
        per_page = 10

    scripts = query.paginate(page=page, per_page=per_page, error_out=False)
    if wants_json:
        scripts = query.all()
        script_names = [script.name for script in scripts]
        return jsonify({
            "workflows": script_names,
        })
    else:
        # return HTML
        return render_template("library.html", scripts=scripts, deck_list=deck_list, current_deck_name=deck_name,
                               current_sort_by=sort_by, current_order=order, current_per_page=per_page,
                               compat=_compatibility_by_name(scripts.items),
                               tag_filter=_tag_filter_view(tag_counts, show, hide, hidden_count),
                               row_tags=_row_tags(scripts.items, hide))


def _tag_filter(tag_counts, wants_json):
    """The tags to show only and the tags to hide, ``(show, hide)``, for this request.

    They come from the ``tag`` and ``hide_tag`` arguments when the request has either one, and
    a page opened that way is remembered for the user. Without them the browser gets the filter
    remembered last, so hidden tags stay hidden from one visit to the next, and a JSON request
    gets none. A tag in both lists is hidden. In the browser a tag no workflow carries any more
    is dropped, so a filter chosen before its last workflow went cannot empty the page.
    """
    known = {tag for tag, _ in tag_counts}
    explicit = "tag" in request.args or "hide_tag" in request.args
    if explicit:
        show, hide = request.args.getlist("tag"), request.args.getlist("hide_tag")
    elif wants_json:
        return [], []
    else:
        show, hide = _saved_tag_filter()
    hide = [tag for tag in dict.fromkeys(hide) if tag in known]
    # a JSON client asking for a tag nobody carries gets no workflows rather than all of them
    show = [tag for tag in dict.fromkeys(show) if tag and tag not in hide and (wants_json or tag in known)]
    if explicit and not wants_json:
        _save_tag_filter(show, hide)
    return show, hide


def _saved_tag_filter():
    """The tag filter this user last chose on the library page, ``(show, hide)``."""
    user = current_user._get_current_object()
    if isinstance(user, User):
        saved = (user.settings or {}).get(TAG_FILTER_SETTING)
    else:  # a demo-mode visitor has no account to keep it in
        saved = session.get(TAG_FILTER_SETTING)
    saved = saved or {}
    return list(saved.get("show") or []), list(saved.get("hide") or [])


def _save_tag_filter(show, hide):
    """Remember the tag filter for the next visit: in the user's settings, or for a demo-mode
    visitor in the browser session."""
    value = {"show": list(show), "hide": list(hide)}
    user = current_user._get_current_object()
    if not isinstance(user, User):
        session[TAG_FILTER_SETTING] = value
        return
    settings = dict(user.settings or {})
    if settings.get(TAG_FILTER_SETTING) == value:
        return
    settings[TAG_FILTER_SETTING] = value
    user.settings = settings  # a new dict: the JSON column only notices a new value
    db.session.commit()


def _tag_filter_url(show, hide):
    """The library page filtered by these tags, keeping its search, deck, sort and page size.

    A filter with no tags still says ``tag=``, so the page clears the remembered one instead
    of falling back to it.
    """
    args = {key: request.args[key] for key in _KEPT_ARGS if request.args.get(key)}
    args["tag"] = list(show) or [""]
    if hide:
        args["hide_tag"] = list(hide)
    return url_for("library.load_from_database", **args)


def _tag_filter_view(tag_counts, show, hide, hidden_count):
    """What the Tags menu and the summary of the filter above the table show."""
    def without(tags, tag):
        return [other for other in tags if other != tag]

    tags = []
    for tag, count in tag_counts:
        state = "show" if tag in show else "hide" if tag in hide else None
        tags.append({
            "name": tag,
            "count": count,
            "colour": tag_colour(tag),
            "state": state,
            # each button turns its own state on or off, and takes the tag out of the other list
            "show_url": _tag_filter_url(without(show, tag) if state == "show" else show + [tag], without(hide, tag)),
            "hide_url": _tag_filter_url(without(show, tag), without(hide, tag) if state == "hide" else hide + [tag]),
        })
    return {
        "tags": tags,
        "show": [{"name": tag, "colour": tag_colour(tag), "remove_url": _tag_filter_url(without(show, tag), hide)}
                 for tag in show],
        "hide": [{"name": tag, "colour": tag_colour(tag), "remove_url": _tag_filter_url(show, without(hide, tag))}
                 for tag in hide],
        "hidden_count": hidden_count,
        "clear_url": _tag_filter_url([], []),
    }


def _row_tags(scripts, hide):
    """``{workflow name: [tag, ...]}`` for the listed workflows; a tag links to the workflows that
    have it, still leaving out the hidden ones."""
    return {
        name: [{"name": tag, "colour": tag_colour(tag),
                "url": _tag_filter_url([tag], [other for other in hide if other != tag])}
               for tag in tags]
        for name, tags in tags_by_workflow(script.name for script in scripts).items()
    }


def _compatibility_by_name(scripts):
    """``{workflow name: {...}}`` for the listed workflows that no longer fit the deck.

    Only workflows belonging to the loaded deck are checked. One saved against a
    different deck is not broken, it is simply for another platform - the deck
    column already says so, and flagging every one of them would make the whole
    table red.

    Checking is limited to the current page of results, which the route has
    already paginated.
    """
    reference = current_reference()
    if not reference.enabled or not reference.deck_name:
        return {}

    flagged = {}
    for script in scripts:
        if script.deck != reference.deck_name:
            continue
        steps = script_issue_summary(script, reference)
        if not steps:
            continue
        flagged[script.name] = {
            "count": len(steps),
            "blocking": any(step["blocking"] for step in steps),
            "detail": [f"step {step['id']}: {step['summary']}" for step in steps],
        }
    return flagged


@library.post("/", strict_slashes=False)
@login_required
def save_as():
    """
    .. :quickref: Script Database; save the script as

    save the current workflow script as

    .. http:post:: /library

    : form run_name: new workflow name
    : form tags: optional comma-separated tags; when given, they replace the workflow's tags
    :status 302: redirect to :http:get:`/ivoryos/draft`

    """
    if request.method == "POST":
        run_name = request.form.get("run_name")
        description = request.form.get("description")
        ## TODO: check if run_name is valid
        register_workflow = request.form.get("register_workflow")
        tags = request.form.get("tags")  # None from a form without the field: the tags stay as they are
        try:
            tags = None if tags is None else clean_tags(tags)
        except ValueError as e:
            status = {"success": False, "error": str(e)}
        else:
            script = get_script_file()
            script.save_as(run_name)
            script.registered = register_workflow == "on"
            script.author = current_user.get_id()
            script.description = description
            post_script_file(script)
            status = publish()
            if status["success"] and tags is not None:
                set_tags(script.name, tags)
                db.session.commit()
        if request.accept_mimetypes.best_match(['application/json', 'text/html']) == 'application/json':
            return jsonify(status)
        else:
            if status["success"]:
                flash("Script saved successfully")
            else:
                flash(status["error"], "error")
            return redirect(url_for('design.experiment_builder'))

