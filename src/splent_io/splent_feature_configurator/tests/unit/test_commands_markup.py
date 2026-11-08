"""The build commands are drawn one line per command, in unbreakable pieces.

The aside is narrow, so a feature:install does not fit on one line. A command
wraps only between its pieces (the subcommand, each argument, each option with
its value) and its next lines share one indent, so every command lines up the
same way. Copying still gives the exact commands, one per line.
"""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

PAGE = (
    Path(__file__).resolve().parents[2]
    / "templates"
    / "configurator"
    / "configure.html"
).read_text()

# A document with just what renderCommands touches, and a serializer that
# writes the tree back as markup.
HARNESS = r"""
function El(tag) { this.tag = tag; this.className = ""; this.children = []; this._text = null; }
El.prototype.appendChild = function (c) { this.children.push(c); return c; };
Object.defineProperty(El.prototype, "textContent", {
    get: function () { return this._text !== null ? this._text : this.children.map(function (c) { return c.textContent; }).join(""); },
    set: function (v) { this._text = String(v); this.children = []; }
});
function Text(v) { this.textContent = v; }
var document = {
    createElement: function (t) { return new El(t); },
    createTextNode: function (v) { return new Text(v); }
};
function html(node) {
    if (node instanceof Text) { return node.textContent; }
    var inner = node._text !== null ? node._text : node.children.map(html).join("");
    return "<" + node.tag + ' class="' + node.className + '">' + inner + "</" + node.tag + ">";
}
var commandsText = "";
var commandsPre = new El("pre");
%(functions)s
renderCommands(%(commands)s);
process.stdout.write(JSON.stringify({ html: commandsPre.children.map(html), text: commandsText }));
"""


def _functions():
    start = PAGE.index("    function commandChunks(command) {")
    end = PAGE.index("    function render(data) {")
    return PAGE[start:end]


def _render(commands):
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    script = HARNESS % {"functions": _functions(), "commands": json.dumps(commands)}
    result = subprocess.run(
        [node, "-e", script], capture_output=True, text=True, timeout=30, check=True
    )
    return json.loads(result.stdout)


def _chunks(line):
    return re.findall(r'<span class="cfg-cmd__chunk">([^<]*)</span>', line)


def test_copy_takes_the_commands_not_the_markup():
    assert "commandsPre.textContent;" not in PAGE
    assert 'commandsText = commands.join("\\n")' in PAGE


def test_the_lines_wrap_with_one_hanging_indent():
    assert (
        "#cfg-commands .cfg-cmd { display: block; padding-left: 4ch; text-indent: -4ch; }"
        in PAGE
    )
    assert (
        "#cfg-commands .cfg-cmd__chunk { display: inline-block; white-space: pre;"
        in PAGE
    )


def test_a_feature_install_is_subcommand_package_and_options():
    out = _render(
        [
            "splent feature:install splent-io/splent_feature_session_filesystem --pinned --version v1.2.0"
        ]
    )

    assert out["html"][0].startswith('<span class="cfg-cmd">')
    assert _chunks(out["html"][0]) == [
        "splent feature:install",
        "splent-io/splent_feature_session_filesystem",
        "--pinned --version v1.2.0",
    ]


def test_each_option_keeps_its_value():
    out = _render(
        ["splent product:create my_app --spl cms_spl --spl-doi 10.5281/zenodo.21954373"]
    )

    assert _chunks(out["html"][0]) == [
        "splent product:create",
        "my_app",
        "--spl cms_spl",
        "--spl-doi 10.5281/zenodo.21954373",
    ]


def test_a_trailing_flag_is_a_piece_of_its_own():
    out = _render(
        [
            "splent product:deselect",
            "splent product:derive --dev",
            "splent feature:install splent-io/splent_feature_auth --editable",
        ]
    )

    assert _chunks(out["html"][0]) == ["splent product:deselect"]
    assert _chunks(out["html"][1]) == ["splent product:derive", "--dev"]
    assert _chunks(out["html"][2])[-1] == "--editable"


def test_copy_still_gets_the_commands_verbatim():
    commands = [
        "splent product:deselect",
        "splent feature:install splent-io/splent_feature_auth --pinned --version v1.19.1",
    ]

    assert _render(commands)["text"] == "\n".join(commands)
