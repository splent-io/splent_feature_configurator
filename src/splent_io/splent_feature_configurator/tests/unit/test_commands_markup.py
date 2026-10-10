"""The build commands are drawn one element per command and per argument.

Plain text in the terminal block broke arguments at their hyphens on a phone
('--pin' / 'ned'). skin_store keeps a .store-cmd line and each .store-cmd__arg
whole, so the page has to hand it that structure. Copying still gives the
exact commands, one per line, whatever the markup.
"""

from pathlib import Path

PAGE = (
    Path(__file__).resolve().parents[2]
    / "templates"
    / "configurator"
    / "configure.html"
).read_text()


def test_each_command_and_argument_gets_its_own_element():
    assert '"store-cmd"' in PAGE
    assert '"store-cmd__arg"' in PAGE


def test_a_command_is_a_line_of_its_own_without_the_skin():
    assert "#cfg-commands .store-cmd { display: block; }" in PAGE


def test_copy_takes_the_commands_not_the_markup():
    assert "commandsPre.textContent;" not in PAGE
    assert 'commandsText = commands.join("\\n")' in PAGE


# ── Package arguments split at their slash ──────────────────────────────
#
# renderCommands() built one box per argument but kept
# "splent-io/splent_feature_session_filesystem" whole, so on a 390px phone it
# broke at the hyphen of the org and then in the middle of the name. Now an
# argument with a slash is two .store-cmd__part boxes, the same markup as the
# marketplace's command macro, and skin_store breaks after the slash.

import json  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402

import pytest  # noqa: E402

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
    start = PAGE.index("    function commandParts(word) {")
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


def test_the_page_splits_package_arguments():
    assert 'part.className = "store-cmd__part"' in PAGE
    assert 'word.lastIndexOf("/")' in PAGE


def test_a_package_argument_becomes_org_and_name():
    out = _render(
        [
            "splent feature:install splent-io/splent_feature_session_filesystem --pinned --version v1.2.0"
        ]
    )

    assert out["html"][0] == (
        '<span class="store-cmd">'
        '<span class="store-cmd__arg">splent</span> '
        '<span class="store-cmd__arg">feature:install</span> '
        '<span class="store-cmd__arg">'
        '<span class="store-cmd__part">splent-io/</span>'
        '<span class="store-cmd__part">splent_feature_session_filesystem</span>'
        "</span> "
        '<span class="store-cmd__arg">--pinned</span> '
        '<span class="store-cmd__arg">--version</span> '
        '<span class="store-cmd__arg">v1.2.0</span>'
        "</span>"
    )


def test_a_doi_splits_after_its_last_slash():
    out = _render(
        ["splent product:create my_app --spl cms_spl --spl-doi 10.5281/zenodo.21954373"]
    )

    assert (
        '<span class="store-cmd__part">10.5281/</span>'
        '<span class="store-cmd__part">zenodo.21954373</span>'
    ) in out["html"][0]


def test_arguments_without_a_slash_stay_one_box():
    out = _render(["splent product:deselect", "splent product:derive --dev"])

    assert "store-cmd__part" not in "".join(out["html"])
    assert out["html"][1].count("store-cmd__arg") == 3


def test_an_argument_ending_in_a_slash_is_left_whole():
    out = _render(["ls dir/"])

    assert '<span class="store-cmd__arg">dir/</span>' in out["html"][0]


def test_copy_still_gets_the_commands_verbatim():
    commands = [
        "splent product:deselect",
        "splent feature:install splent-io/splent_feature_auth --pinned --version v1.19.1",
    ]

    assert _render(commands)["text"] == "\n".join(commands)
