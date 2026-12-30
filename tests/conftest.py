"""Loaded before any test module: tests must never touch a real database."""
import os, tempfile

TEST_DB = 'sqlite:///' + os.path.join(tempfile.mkdtemp(prefix='smartwms-test-'), 'test.sqlite3')
os.environ['DATABASE_URL'] = TEST_DB
os.environ['APP_ENV'] = 'test'
