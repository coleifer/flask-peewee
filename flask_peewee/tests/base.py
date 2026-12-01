import contextlib
import logging
import unittest

from flask_peewee import utils
from flask_peewee.tests import test_app
from flask_peewee.tests.test_app import AModel
from flask_peewee.tests.test_app import BDetails
from flask_peewee.tests.test_app import BModel
from flask_peewee.tests.test_app import CModel
from flask_peewee.tests.test_app import Comment
from flask_peewee.tests.test_app import DModel
from flask_peewee.tests.test_app import EModel
from flask_peewee.tests.test_app import Flag
from flask_peewee.tests.test_app import FModel
from flask_peewee.tests.test_app import ApiToken
from flask_peewee.tests.test_app import GModel
from flask_peewee.tests.test_app import HModel
from flask_peewee.tests.test_app import HashedDoc
from flask_peewee.tests.test_app import HashedToken
from flask_peewee.tests.test_app import Ping
from flask_peewee.tests.test_app import Tweet
from flask_peewee.tests.test_app import Message
from flask_peewee.tests.test_app import Label
from flask_peewee.tests.test_app import Labeled
from flask_peewee.tests.test_app import Link
from flask_peewee.tests.test_app import Note
from flask_peewee.tests.test_app import Reply
from flask_peewee.tests.test_app import ScopedItem
from flask_peewee.tests.test_app import ScopedRef
from flask_peewee.tests.test_app import Tag
from flask_peewee.tests.test_app import Tagged
from flask_peewee.tests.test_app import User


class FlaskPeeweeTestCase(unittest.TestCase):
    # use a cheap hashing method so the suite is not dominated by scrypt.
    def setUp(self):
        utils.PASSWORD_HASH_METHOD = 'pbkdf2:sha256:1'

        # drop_tables/create_tables resolve foreign-key ordering for us.
        models = [User, Message, Note, Comment, EModel, FModel, GModel,
                  HModel, Ping, ApiToken, Tweet, ScopedItem, ScopedRef, Link,
                  HashedToken, HashedDoc, Label, Labeled, Reply, Flag, Tag,
                  Tagged]
        test_app.db.database.drop_tables(models)
        test_app.db.database.create_tables(models)

        self.flask_app = test_app.app
        self.flask_app._template_context = {}

        self.app = test_app.app.test_client()

    @contextlib.contextmanager
    def capture_sql(self):
        # yields a list that collects every statement peewee logs in the block.
        queries = []

        class Handler(logging.Handler):
            def emit(self, record):
                queries.append(record.getMessage())

        logger = logging.getLogger('peewee')
        level, handler = logger.level, Handler()
        logger.setLevel(logging.DEBUG)
        logger.addHandler(handler)
        try:
            yield queries
        finally:
            logger.removeHandler(handler)
            logger.setLevel(level)

    def create_user(self, username, password, **kwargs):
        user = User(username=username, email=kwargs.pop('email', ''), **kwargs)
        user.set_password(password)
        user.save()
        return user

    def create_message(self, user, content, **kwargs):
        return Message.create(user=user, content=content, **kwargs)

    def create_users(self):
        users = [
            self.create_user('admin', 'admin', admin=True),
            self.create_user('normal', 'normal'),
            self.create_user('inactive', 'inactive', active=False),
        ]
        self.admin, self.normal, self.inactive = users
        return users

    def get_context(self, var_name):
        if var_name not in self.flask_app._template_context:
            raise KeyError('%s not in template context' % var_name)
        return self.flask_app._template_context[var_name]

    def assertContext(self, key, value):
        self.assertEqual(self.get_context(key), value)
