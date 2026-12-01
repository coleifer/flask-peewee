import datetime
import json

from flask import request
from werkzeug.exceptions import NotFound

from flask_peewee.utils import PaginatedQuery
from flask_peewee.utils import check_password
from flask_peewee.utils import deserialize_datetime
from flask_peewee.utils import get_hexdigest
from flask_peewee.utils import get_model_from_dictionary
from flask_peewee.utils import get_next
from flask_peewee.utils import get_object_or_404
from flask_peewee.utils import is_legacy_password
from flask_peewee.utils import is_safe_url
from flask_peewee.utils import make_password
from flask_peewee.utils import path_to_models
from flask_peewee.tests.base import FlaskPeeweeTestCase
from flask_peewee.tests.test_app import Message
from flask_peewee.tests.test_app import Note
from flask_peewee.tests.test_app import User
from flask_peewee.tests.test_app import app as flask_app
from peewee import *


class UtilsTestCase(FlaskPeeweeTestCase):
    def setUp(self):
        super(UtilsTestCase, self).setUp()

    def test_get_object_or_404(self):
        user = self.create_user('test', 'test')

        # test with model as first arg
        self.assertRaises(NotFound, get_object_or_404, User, User.username=='not-here')
        self.assertEqual(user, get_object_or_404(User, User.username=='test'))

        # test with query as first arg
        active = User.select().where(User.active==True)
        inactive = User.select().where(User.active==False)
        self.assertRaises(NotFound, get_object_or_404, active, User.username=='not-here')
        self.assertRaises(NotFound, get_object_or_404, inactive, User.username=='test')
        self.assertEqual(user, get_object_or_404(active, User.username=='test'))

    def test_get_next(self):
        # request.query_string is bytes in werkzeug 3, so get_next must decode
        # it rather than interpolate the bytes repr into the next url.
        with flask_app.test_request_context('/admin/message/?page=2&ordering=-pub_date'):
            self.assertEqual(get_next(),
                             '/admin/message/?page=2&ordering=-pub_date')
        with flask_app.test_request_context('/admin/message/'):
            self.assertEqual(get_next(), '/admin/message/')

    def test_passwords(self):
        p = make_password('testing')
        self.assertTrue(check_password('testing', p))
        self.assertFalse(check_password('testing ', p))
        self.assertFalse(check_password('Testing', p))
        self.assertFalse(check_password('', p))

        p2 = make_password('Testing')
        self.assertFalse(p == p2)

    def make_legacy_password(self, raw_password):
        salt = get_hexdigest('salt', 'salt')[:5]
        return '%s$%s' % (salt, get_hexdigest(salt, raw_password))

    def test_legacy_password_verify(self):
        legacy = self.make_legacy_password('testing')
        self.assertTrue(is_legacy_password(legacy))
        self.assertFalse(is_legacy_password(make_password('testing')))

        # legacy salted-sha1 hashes still verify.
        self.assertTrue(check_password('testing', legacy))
        self.assertFalse(check_password('wrong', legacy))

    def test_legacy_password_upgraded_on_login(self):
        from flask_peewee.tests.test_app import auth

        user = self.create_user('legacy', 'placeholder')
        user.password = self.make_legacy_password('sekret')
        user.save()
        self.assertTrue(is_legacy_password(user.password))

        # wrong password does not authenticate or rehash.
        self.assertFalse(auth.authenticate('legacy', 'nope'))
        self.assertTrue(is_legacy_password(User.get(User.id == user.id).password))

        # correct login verifies and transparently rehashes.
        self.assertTrue(auth.authenticate('legacy', 'sekret'))
        stored = User.get(User.id == user.id).password
        self.assertFalse(is_legacy_password(stored))
        self.assertTrue(check_password('sekret', stored))

    def test_deserialize_datetime(self):
        field = Message.pub_date

        # ISO-8601 (serializer output) and the field's own formats parse.
        self.assertEqual(deserialize_datetime(field, '2026-01-02T03:04:05'),
                         datetime.datetime(2026, 1, 2, 3, 4, 5))
        self.assertEqual(deserialize_datetime(field, '2026-01-02 03:04:05'),
                         datetime.datetime(2026, 1, 2, 3, 4, 5))

        # non-string values pass through untouched.
        now = datetime.datetime.now()
        self.assertIs(deserialize_datetime(field, now), now)
        self.assertIsNone(deserialize_datetime(field, None))

        # an empty string means "no value".
        self.assertIsNone(deserialize_datetime(field, ''))

        # anything unparseable raises (surfaced as a 400 by the REST api).
        self.assertRaises(ValueError, deserialize_datetime, field, 'not-a-date')

        # aware datetimes round-trip: the serializer emits fractional seconds
        # with an offset, and javascript Date.toISOString() emits a trailing Z.
        utc = datetime.timezone.utc
        self.assertEqual(
            deserialize_datetime(field, '2026-01-02T03:04:05.789012+00:00'),
            datetime.datetime(2026, 1, 2, 3, 4, 5, 789012, tzinfo=utc))
        self.assertEqual(
            deserialize_datetime(field, '2026-01-02T03:04:05.789Z'),
            datetime.datetime(2026, 1, 2, 3, 4, 5, 789000, tzinfo=utc))

    def test_is_safe_url(self):
        for good in ('/', '/admin/', '/a/b/?x=1', 'relative/path'):
            self.assertTrue(is_safe_url(good), good)
        for bad in ('', None, 'http://evil.com', 'https://evil.com/x',
                    '//evil.com', 'javascript:alert(1)'):
            self.assertFalse(is_safe_url(bad), bad)

    def test_paginated_query_count_free(self):
        user = self.create_user('u', 'u')
        for i in range(20):
            Note.create(user=user, message='n%02d' % i)

        def get_page(page):
            with flask_app.test_request_context('/?page=%d' % page):
                pq = PaginatedQuery(Note.select().order_by(Note.id), 20,
                                    use_count=False)
                return pq.get_list(), pq.has_next

        # exactly paginate_by rows fills the page with no next page.
        rows, has_next = get_page(1)
        self.assertEqual(len(rows), 20)
        self.assertFalse(has_next)

        extra = Note.create(user=user, message='n20')

        # one row over the boundary means a next page holding just that row.
        rows, has_next = get_page(1)
        self.assertEqual(len(rows), 20)
        self.assertTrue(has_next)

        rows, has_next = get_page(2)
        self.assertEqual(rows, [extra])
        self.assertFalse(has_next)

    def test_paginated_query_has_next(self):
        # has_next answers with or without a count, and before get_list().
        user = self.create_user('u', 'u')
        for i in range(21):
            Note.create(user=user, message='n%02d' % i)

        def has_next(page, use_count):
            with flask_app.test_request_context('/?page=%d' % page):
                pq = PaginatedQuery(Note.select().order_by(Note.id), 20,
                                    use_count=use_count)
                return pq.has_next

        for use_count in (True, False):
            self.assertTrue(has_next(1, use_count))
            self.assertFalse(has_next(2, use_count))

    def test_paginated_query_page_clamped(self):
        # a page past the end is clamped to the last page. isdigit() accepts
        # any number of digits, and a huge page overflows the OFFSET.
        user = self.create_user('u', 'u')
        for i in range(25):
            Note.create(user=user, message='n%02d' % i)

        def get_page(page, **kwargs):
            with flask_app.test_request_context('/?page=%s' % page):
                pq = PaginatedQuery(Note.select().order_by(Note.id), 10,
                                    **kwargs)
                return pq.get_page(), len(list(pq.get_list()))

        self.assertEqual(get_page(2), (2, 10))
        self.assertEqual(get_page(0), (1, 10))
        self.assertEqual(get_page(99999999999999999999), (3, 5))

        # without a count there is no last page, so max_page is the bound.
        self.assertEqual(get_page(99999999999999999999, use_count=False),
                         (PaginatedQuery.max_page, 0))

        # an empty result set has no pages at all.
        Note.delete().execute()
        self.assertEqual(get_page(5), (1, 0))

    def test_get_model_from_dictionary(self):
        class User(Model):
            username = CharField()
            is_admin = BooleanField()

        class Tweet(Model):
            user = ForeignKeyField(User)
            content = TextField()

        user, _ = get_model_from_dictionary(User, {'username': 'cl', 'is_admin': 'false'})
        self.assertEqual(user.username, 'cl')
        self.assertFalse(user.is_admin)

        user, _ = get_model_from_dictionary(User, {'username': 'cl2', 'is_admin': True})
        self.assertEqual(user.username, 'cl2')
        self.assertTrue(user.is_admin)

        _, rel = get_model_from_dictionary(Tweet, {
            'user': {'username': 'cl', 'is_admin': False},
            'content': 'asdf'})
        tweet, user = rel
        self.assertEqual(tweet.content, 'asdf')
        self.assertEqual(tweet.user.username, 'cl')
        self.assertFalse(tweet.user.is_admin)

        self.assertEqual(user.username, 'cl')
        self.assertFalse(user.is_admin)

    def test_path_to_models_multi_segment(self):
        class C(Model):
            pass
        class B(Model):
            c = ForeignKeyField(C)
        class A(Model):
            b = ForeignKeyField(B)
        self.assertEqual(path_to_models(A, 'b__c'), [B, C])
