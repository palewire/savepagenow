"""Configuration file for the Sphinx documentation builder."""

from datetime import UTC, datetime

project = "savepagenow"
author = "Ben Welsh"
year = datetime.now(UTC).year
copyright = f"{year}, {author}"

language = "en"
exclude_patterns = ["_build", "Thumbs.db", ".DS_Store"]
source_suffix = ".md"
master_doc = "index"

extensions = [
    "palewire",
    "myst_parser",
    "sphinx.ext.napoleon",
    "sphinx.ext.autodoc",
]

html_theme = "palewire"
# The palewire extension derives the theme's canonical URL from html_baseurl.
html_baseurl = f"https://palewi.re/docs/{project}/"
# Keep the existing single-column page without a sidebar.
palewire_layout = "narrow"
palewire_navigation = "minimal"
