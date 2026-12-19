from lapidarium.pacts.messages import Message
from tests.factories import marked


def test_a_message_renders_english_on_demand():
    message = Message("/%(route)s/ already lists %(label)s.", route="x", label="100% A")

    assert str(message) == "/x/ already lists 100% A."


def test_a_message_translates_the_messages_it_holds():
    message = Message(
        "No key from %(label)r; %(remedy)s.", label="?", remedy=Message("fix")
    )

    assert message.translated(marked) == "<No key from '?'; <fix>.>"


def test_messages_with_the_same_template_and_values_are_equal():
    assert Message("a %(b)s", b="c") == Message("a %(b)s", b="c")
    assert Message("a %(b)s", b="c") != Message("a %(b)s", b="d")
