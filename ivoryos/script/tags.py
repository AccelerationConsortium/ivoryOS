"""Tags on saved workflows, to group them and filter the library.

A tag belongs to the saved workflow, not to what the workflow does, so tags have a table of
their own, one row per workflow and tag: drafts, exported JSON and compiled code never carry
them, and an older IvoryOS opening the same database ignores the table.
"""
from sqlalchemy import delete, func, select

from ivoryos.models.base import db
from ivoryos.script.models import Script

#: the longest tag accepted, short enough to sit in a chip under a workflow's name
MAX_TAG_LENGTH = 40
#: how many chip colours there are; a tag keeps its colour on every page and every visit
TAG_COLOURS = 6


class ScriptTag(db.Model):
    __tablename__ = 'script_tag'
    script_name = db.Column(db.String(50), db.ForeignKey('script.name', ondelete='CASCADE'),
                            primary_key=True)
    tag = db.Column(db.String(MAX_TAG_LENGTH), primary_key=True)


def clean_tags(tags) -> list:
    """``tags`` as they are stored: trimmed, inner spaces collapsed, blanks and repeats dropped.

    ``tags`` is a list, or one string of comma-separated tags as typed in a form; a comma
    always separates two tags. Repeats are found ignoring case (``Test`` repeats ``test``),
    and the first spelling is kept, in the order given.

    :raises ValueError: for a tag longer than :data:`MAX_TAG_LENGTH`
    """
    if tags is None:
        return []
    if isinstance(tags, str):
        tags = [tags]
    cleaned, seen = [], set()
    for item in tags:
        for tag in str(item).split(","):
            tag = " ".join(tag.split())
            if not tag or tag.casefold() in seen:
                continue
            if len(tag) > MAX_TAG_LENGTH:
                raise ValueError(f"A tag can be at most {MAX_TAG_LENGTH} characters: “{tag}”")
            seen.add(tag.casefold())
            cleaned.append(tag)
    return cleaned


def set_tags(script_name: str, tags) -> list:
    """Give the saved workflow ``script_name`` exactly ``tags``, and return them as stored.

    A tag that other workflows already carry under other capitals takes their spelling, so
    ``Test`` added here joins their ``test`` rather than starting a second tag. The caller
    commits.

    :raises ValueError: for a tag longer than :data:`MAX_TAG_LENGTH`
    """
    wanted = clean_tags(tags)
    others = db.session.execute(
        select(ScriptTag.tag).where(ScriptTag.script_name != script_name).distinct()
    ).scalars()
    spelling = {tag.casefold(): tag for tag in others}
    stored = [spelling.get(tag.casefold(), tag) for tag in wanted]
    delete_tags(script_name)
    db.session.add_all(ScriptTag(script_name=script_name, tag=tag) for tag in stored)
    return sorted(stored, key=str.casefold)


def delete_tags(script_name: str):
    """Remove every tag of ``script_name``. The caller commits.

    Deleting the workflow does this too, through the foreign key, where the database enforces it.
    """
    db.session.execute(delete(ScriptTag).where(ScriptTag.script_name == script_name))


def tags_by_workflow(script_names) -> dict:
    """``{workflow name: [tag, ...]}`` for those of ``script_names`` that have tags."""
    names = list(script_names)
    if not names:
        return {}
    rows = db.session.execute(
        select(ScriptTag.script_name, ScriptTag.tag).where(ScriptTag.script_name.in_(names))
    ).all()
    by_name = {}
    for name, tag in rows:
        by_name.setdefault(name, []).append(tag)
    return {name: sorted(tags, key=str.casefold) for name, tags in by_name.items()}


def workflow_tags(script_name) -> list:
    """The tags of the saved workflow ``script_name``; none for an unsaved draft."""
    if not script_name:
        return []
    return tags_by_workflow([script_name]).get(script_name, [])


def library_tags() -> list:
    """Every tag in the library and how many workflows carry it, ``[(tag, count), ...]`` by name."""
    rows = db.session.execute(
        select(ScriptTag.tag, func.count())
        .join(Script, Script.name == ScriptTag.script_name)
        .group_by(ScriptTag.tag)
    ).all()
    return sorted(((tag, count) for tag, count in rows), key=lambda row: row[0].casefold())


def tagged_with(tags):
    """The names of the workflows carrying any of ``tags``, to use as ``Script.name.in_(...)``."""
    return select(ScriptTag.script_name).where(ScriptTag.tag.in_(list(tags)))


def tag_colour(tag: str) -> int:
    """Which of the :data:`TAG_COLOURS` chip colours ``tag`` is drawn in.

    ``library_tags.js`` hashes a tag the same way, so a tag typed in the tag editor already
    has the colour it will have once saved.
    """
    value = 0
    for char in tag.lower():
        value = (value * 31 + ord(char)) % 4294967296
    return value % TAG_COLOURS
