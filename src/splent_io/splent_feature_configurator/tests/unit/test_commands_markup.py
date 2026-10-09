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
