# Configuration file for the Sphinx documentation builder.

from pathlib import Path

import tomllib


# -- Project information -----------------------------------------------------

project = "plone.observability"
copyright = "2026, BlueDynamics Alliance"  # noqa: A001
author = "Jens Klein and contributors"

# single source of truth for the version: pyproject.toml
_pyproject = Path(__file__).parents[2] / "pyproject.toml"
release = tomllib.loads(_pyproject.read_text())["project"]["version"]

# -- General configuration ---------------------------------------------------

extensions = [
    "myst_parser",
    "sphinxcontrib.mermaid",
    "sphinx_design",
    "sphinx_copybutton",
]

myst_enable_extensions = [
    "deflist",
    "colon_fence",
    "fieldlist",
]

myst_fence_as_directive = ["mermaid"]

templates_path = ["_templates"]
exclude_patterns = []

# mermaid options
mermaid_output_format = "raw"

# -- Options for HTML output -------------------------------------------------

html_theme = "shibuya"

html_baseurl = "https://plone.github.io/plone.observability/"

html_theme_options = {
    "logo_target": "/plone.observability/",
    "og_image_url": "https://plone.github.io/plone.observability/_static/og-image.png",
    "accent_color": "cyan",
    "color_mode": "dark",
    "dark_code": True,
    "nav_links": [
        {"title": "Cloudbrine", "url": "https://cloudbrine.org/"},
        {
            "title": "GitHub",
            "url": "https://github.com/plone/plone.observability",
        },
        {
            "title": "PyPI",
            "url": "https://pypi.org/project/plone.observability/",
        },
    ],
}

html_extra_path = ["llms.txt", "_redirects"]
html_static_path = ["_static"]
html_logo = "_static/logo-web.png"
html_favicon = "_static/favicon.ico"
