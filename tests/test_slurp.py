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
    (['karma', '--days=abc'], '--days must be a number.'),
    (['karma', '--days=0'], '--days must be greater than 0.'),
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


def test_usage_karma_parses():
    args = docopt.docopt(slurp.__doc__,
                         argv=['karma', '--channel=pics', '--days=3', '--rpm=20'])
    assert args['karma']
    assert args['--channel'] == 'pics'
    assert args['--days'] == '3'
    assert args['--rpm'] == '20'


class FakePost:
    def __init__(self, author, fullname, created_utc):
        self.author = author
        self.author_fullname = fullname
        self.created_utc = created_utc


class FakeDeletedPost:
    author = None
    created_utc = 0


def test_recent_authors_dedupes_and_stops_at_cutoff():
    now = 10 * 86400
    deleted = FakeDeletedPost()
    deleted.created_utc = now - 200
    posts = [
        FakePost('alice', 't2_a', now - 100),
        deleted,
        FakePost('bob', 't2_b', now - 300),
        FakePost('alice', 't2_a', now - 400),
        FakePost('carol', 't2_c', now - 2 * 86400),  # older than cutoff
        FakePost('dave', 't2_d', now - 100),  # never reached
    ]

    class FakeSubreddit:
        def new(self, limit):
            assert limit is None
            return iter(posts)

    assert slurp.recent_authors(FakeSubreddit(), 1, now=now) == {
        't2_a': 'alice', 't2_b': 'bob'}


def test_karma_report_sorts_by_total_karma(monkeypatch):
    class FakeUser:
        def __init__(self, name, link, comment):
            self.name, self.link_karma, self.comment_karma = name, link, comment

    looked_up = []

    class FakeRedditors:
        def partial_redditors(self, ids):
            looked_up.extend(ids)
            return [FakeUser('alice', 10, 5), FakeUser('bob', 1, 100),
                    FakeUser('carol', 50, 0)]

    class FakeReddit:
        redditors = FakeRedditors()

        def subreddit(self, name):
            assert name == 'pics'
            return 'sub'

    monkeypatch.setattr(slurp, 'recent_authors',
                        lambda sub, days: {'t2_a': 'alice', 't2_b': 'bob',
                                           't2_c': 'carol'})
    rows = slurp.karma_report(FakeReddit(), 'pics', 7)
    assert looked_up == ['t2_a', 't2_b', 't2_c']
    assert rows == [('bob', 1, 100), ('carol', 50, 0), ('alice', 10, 5)]


def test_print_karma(capsys):
    slurp.print_karma([('bob', 1, 1500), ('alice', 2, 3)])
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].split() == ['#', 'User', 'Total', 'karma', 'Post', 'karma',
                                'Comment', 'karma']
    assert lines[2].split() == ['1', 'bob', '1,501', '1', '1,500']
    assert lines[3].split() == ['2', 'alice', '5', '2', '3']
