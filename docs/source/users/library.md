# Library

The **Library** lists every saved workflow. Open one to edit or run it.

```{image} ../_static/screenshots/library.png
:alt: The Design Library with two saved workflows, each with a tag
:width: 1440px
```

1. **Filters**. **Deck** lists the workflows of one platform ("deck"): each workflow remembers
   the deck it was built for. **Tags** shows only, or hides, the workflows with a tag (see
   [Tags](#tags) below).
2. **Search** workflows by name.
3. A workflow's **tags**. The tag button beside its name adds or removes them.
4. **Open** loads it into the [designer](workflow-designer.md). From there, **Prepare Run**
   takes it to the [Execution](execution.md) page.

**Delete** removes a workflow from the library; runs already made with it stay on the
[Data](data.md) page. A workflow's **Status** is `editing`, or `finalized` once editing was
disabled, after which it can only be saved under a new name.

Integrators can have a folder of workflow templates imported into the library each time
IvoryOS starts, so commonly used workflows are always available (`ivoryos.run(templates_dir=...)`).

## Tags

Tags group workflows: by project, by instrument, or to mark the ones that are only a test.
To tag a workflow, click the tag button beside its name. Type a tag and press Enter or a
comma, or click one already used in the library, then **Save tags**. **Save As** in the
designer has a **Tags** field too, filled in with the tags of the workflow being copied.
Only a workflow's author, or the admin, can change its tags. Capitals do not make a new tag:
`Test` is the same tag as `test`.

```{image} ../_static/screenshots/library-tags.png
:alt: The Tags menu, with the test tag hidden
:width: 1440px
```

1. **Only** lists just the workflows with that tag. Choose it on several tags to list the
   workflows with any of them. Clicking a tag under a workflow's name does the same.
2. **Hide** leaves out the workflows with that tag, such as the `test` or `temp` ones. A
   workflow with a hidden tag stays hidden even if it also has a tag chosen with **Only**.
3. The bar above the table shows the tags in use and how many workflows they hide. The
   Library keeps them for your next visit, so they stay until you remove one with its **×** or
   click **Clear tag filter**.
