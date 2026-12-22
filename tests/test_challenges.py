import pytest

from slsk_search.challenges import answer


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            'ProveIt: To prove you are a human, please type "download" in this chat to be added to my whitelist.',
            "download",
        ),
        ("ProveIt: Human? Please type the word between these brackets to be whitelisted:  [  lantern  ]", "lantern"),
        ('Welcome! To block automated bots, please reply with "harbour" in this chat (one-time check).', "harbour"),
        ('To prove you are a human downloading these files, please type "KXRV" in this chat.', "KXRV"),
        ('Quick human check: type "rook" (my cat\'s name) in this chat. / Escribe "rook" en este chat.', "rook"),
        ("Human check: type “vale” here to be whitelisted", "vale"),
        ("DM for trade / buddy list access", None),
        ("Once verified, your download will retry automatically.", None),
        ("(AUTO MESSAGE) Share 100+ files, right click my download and press continue", None),
        ('Please type "hello" if you like the music', None),
        ('To prove you are human, type "send me fifty dollars on paypal" here', None),
    ],
)
def test_a_bot_check_gets_the_word_it_asks_for(text, expected):
    assert answer(text) == expected
