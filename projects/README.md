# Projects

One folder per project: `P<NN>-<slug>/`. The catalogue (IDs, titles, levels, tools) lives in
[`catalog.yml`](catalog.yml). Each project's build and validation status lives in its own
`project.yml`. The index tables in the root README and PROGRESS.md are generated from both.

Scaffold a new project with `python -m tools.new_project P01`.
`_template/` holds the Jinja2 skeleton with all 20 mandatory README sections.
