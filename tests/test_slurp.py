import json

import docopt
import pytest

import slurp
from providers import gfycat


def test_subst_title():
    assert slurp.subst_title('a b/c') == 'a_b_c'


def test_config_path_uses_home(monkeypatch, tmp_path):
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.delenv('APPDATA', raising=False)
    assert slurp.config_path() == str(tmp_path / '.config' / 'slurp.json')


def test_usage_configure_parses():
    args = docopt.docopt(slurp.__doc__, argv=[
        'configure', '--client-id=abc', '--client-secret=xyz',
    ])
    assert args['--client-id'] == 'abc'
    assert args['--client-secret'] == 'xyz'


def test_configure_reddit_writes_config(monkeypatch, tmp_path):
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.delenv('APPDATA', raising=False)
    args = {'--client-id': 'abc', '--client-secret': 'xyz',
            '--username': None, '--password': None}
    assert slurp.configure_reddit(args) == 0

    config = tmp_path / '.config' / 'slurp.json'
    assert config.exists()


def test_configure_reddit_stores_username_password(monkeypatch, tmp_path):
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.delenv('APPDATA', raising=False)
    args = {'--client-id': 'abc', '--client-secret': 'xyz',
            '--username': 'bob', '--password': 'hunter2'}
    assert slurp.configure_reddit(args) == 0

    config = tmp_path / '.config' / 'slurp.json'
    data = json.loads(config.read_text())
    assert data['username'] == 'bob'
    assert data['password'] == 'hunter2'


class _FakePost:
    def __init__(self, url, media=None):
        self.url = url
        self.media = media


def test_find_media_link_dispatches_to_matching_provider(monkeypatch):
    monkeypatch.setattr(gfycat, 'resolve', lambda url: 'resolved-url')
    post = _FakePost('https://gfycat.com/something')
    assert slurp.find_media_link(post) == 'resolved-url'


def test_find_media_link_falls_back_to_reddit_video():
    post = _FakePost(
        'https://example.com/no-match',
        media={'reddit_video': {'fallback_url': 'https://v.redd.it/abc'}},
    )
    assert slurp.find_media_link(post) == 'https://v.redd.it/abc'


class _FakeResponse:
    def __init__(self, content, ok=True):
        self.content = content
        self.ok = ok


def test_save_failed_page_writes_html(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        slurp.requests, 'get',
        lambda url, timeout, headers: _FakeResponse(b'<html>mystery</html>'),
    )
    post = _FakePost('https://example.com/gallery/abc')
    post.id = 'abc123'

    target = slurp.save_failed_page(post)

    saved = tmp_path / '_failed' / 'abc123.html'
    assert saved.read_bytes() == b'<html>mystery</html>'
    assert target == str(saved.relative_to(tmp_path))


def test_usage_rpm_parses():
    args = docopt.docopt(slurp.__doc__, argv=['--channel=pics', '--rpm=30'])
    assert args['--rpm'] == '30'


def test_throttled_requestor_spaces_calls(monkeypatch):
    clock = [100.0]
    sleeps = []

    def fake_sleep(secs):
        sleeps.append(secs)
        clock[0] += secs

    monkeypatch.setattr(slurp.time, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(slurp.time, 'sleep', fake_sleep)
    monkeypatch.setattr(slurp.prawcore.Requestor, 'request',
                        lambda self, *a, **kw: 'ok')

    requestor = slurp.ThrottledRequestor(user_agent='test-agent', rpm=30)
    assert requestor.request('GET', 'https://oauth.reddit.com/x') == 'ok'
    assert sleeps == []

    clock[0] += 0.5
    requestor.request('GET', 'https://oauth.reddit.com/y')
    assert sleeps == [1.5]

    clock[0] += 5
    requestor.request('GET', 'https://oauth.reddit.com/z')
    assert sleeps == [1.5]


@pytest.mark.parametrize('argv, message', [
    (['--limit=abc'], '--limit must be an integer.'),
    (['--rpm=abc'], '--rpm must be a number.'),
    (['--rpm=0'], '--rpm must be greater than 0.'),
    (['--rpm=-5'], '--rpm must be greater than 0.'),
    (['--rpm=nan'], '--rpm must be greater than 0.'),
])
def test_main_rejects_bad_numeric_options(monkeypatch, tmp_path, capsys,
                                          argv, message):
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.delenv('APPDATA', raising=False)
    (tmp_path / '.config').mkdir()
    (tmp_path / '.config' / 'slurp.json').write_text(
        json.dumps({'client-id': 'abc', 'client-secret': 'xyz'}))

    def no_reddit(*args, **kwargs):
        raise AssertionError('praw.Reddit should not be created')

    monkeypatch.setattr(slurp.praw, 'Reddit', no_reddit)
    monkeypatch.setattr(slurp.sys, 'argv', ['slurp', '--channel=pics'] + argv)

    assert slurp.main() == 1
    assert message in capsys.readouterr().out
