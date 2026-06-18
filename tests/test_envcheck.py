#!/usr/bin/env python3
"""Tests for envcheck-cli."""

import json
import os
import sys
import tempfile
import unittest

# Add parent dir to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from envcheck import parse_env_file, parse_example_file, validate, format_json, TYPE_VALIDATORS


class TestParseEnvFile(unittest.TestCase):
    def test_basic_parsing(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write("FOO=bar\nBAZ=qux\n")
            f.flush()
            result = parse_env_file(f.name)
        os.unlink(f.name)
        self.assertEqual(result, {"FOO": "bar", "BAZ": "qux"})

    def test_quoted_values(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write('FOO="hello world"\nBAZ=\'single quotes\'\n')
            f.flush()
            result = parse_env_file(f.name)
        os.unlink(f.name)
        self.assertEqual(result["FOO"], "hello world")
        self.assertEqual(result["BAZ"], "single quotes")

    def test_export_prefix(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write("export FOO=bar\n")
            f.flush()
            result = parse_env_file(f.name)
        os.unlink(f.name)
        self.assertEqual(result, {"FOO": "bar"})

    def test_comments_skipped(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write("# this is a comment\nFOO=bar\n# another comment\n")
            f.flush()
            result = parse_env_file(f.name)
        os.unlink(f.name)
        self.assertEqual(result, {"FOO": "bar"})

    def test_empty_file(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write("")
            f.flush()
            result = parse_env_file(f.name)
        os.unlink(f.name)
        self.assertEqual(result, {})

    def test_nonexistent_file(self):
        result = parse_env_file("/nonexistent/path")
        self.assertEqual(result, {})


class TestParseExampleFile(unittest.TestCase):
    def test_type_hints(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".example", delete=False) as f:
            f.write("# type:number\nPORT=8080\n# type:url\nREDIS_URL=redis://localhost\n")
            f.flush()
            result = parse_example_file(f.name)
        os.unlink(f.name)
        self.assertEqual(result["PORT"].var_type, "number")
        self.assertEqual(result["REDIS_URL"].var_type, "url")

    def test_required_hint(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".example", delete=False) as f:
            f.write("# required\nAPI_KEY=\n")
            f.flush()
            result = parse_example_file(f.name)
        os.unlink(f.name)
        self.assertTrue(result["API_KEY"].required)


class TestTypeValidators(unittest.TestCase):
    def test_string(self):
        self.assertTrue(TYPE_VALIDATORS["string"]("hello"))
        self.assertFalse(TYPE_VALIDATORS["string"](""))

    def test_number(self):
        self.assertTrue(TYPE_VALIDATORS["number"]("42"))
        self.assertTrue(TYPE_VALIDATORS["number"]("3.14"))
        self.assertTrue(TYPE_VALIDATORS["number"]("-1"))
        self.assertFalse(TYPE_VALIDATORS["number"]("abc"))

    def test_url(self):
        self.assertTrue(TYPE_VALIDATORS["url"]("https://example.com"))
        self.assertTrue(TYPE_VALIDATORS["url"]("redis://localhost:6379"))
        self.assertFalse(TYPE_VALIDATORS["url"]("not-a-url"))

    def test_email(self):
        self.assertTrue(TYPE_VALIDATORS["email"]("user@example.com"))
        self.assertFalse(TYPE_VALIDATORS["email"]("no-at-sign"))

    def test_boolean(self):
        self.assertTrue(TYPE_VALIDATORS["boolean"]("true"))
        self.assertTrue(TYPE_VALIDATORS["boolean"]("yes"))
        self.assertTrue(TYPE_VALIDATORS["boolean"]("0"))
        self.assertFalse(TYPE_VALIDATORS["boolean"]("maybe"))

    def test_ip(self):
        self.assertTrue(TYPE_VALIDATORS["ip"]("192.168.1.1"))
        self.assertTrue(TYPE_VALIDATORS["ip"]("0.0.0.0"))
        self.assertFalse(TYPE_VALIDATORS["ip"]("999.999.999.999"))
        self.assertFalse(TYPE_VALIDATORS["ip"]("not-an-ip"))


class TestValidation(unittest.TestCase):
    def _write_temp(self, content, suffix):
        f = tempfile.NamedTemporaryFile(mode="w", suffix=suffix, delete=False)
        f.write(content)
        f.flush()
        f.close()
        return f.name

    def test_missing_variable(self):
        ex = self._write_temp("FOO=bar\nBAZ=\n", ".example")
        env = self._write_temp("FOO=bar\n", ".env")
        report = validate(ex, env)
        missing = [r for r in report.results if r.status == "missing"]
        self.assertEqual(len(missing), 1)
        self.assertEqual(missing[0].name, "BAZ")
        os.unlink(ex)
        os.unlink(env)

    def test_extra_variable(self):
        ex = self._write_temp("FOO=bar\n", ".example")
        env = self._write_temp("FOO=bar\nEXTRA=1\n", ".env")
        report = validate(ex, env)
        extra = [r for r in report.results if r.status == "extra"]
        self.assertEqual(len(extra), 1)
        self.assertEqual(extra[0].name, "EXTRA")
        os.unlink(ex)
        os.unlink(env)

    def test_type_mismatch(self):
        ex = self._write_temp("# type:number\nPORT=8080\n", ".example")
        env = self._write_temp("PORT=notanumber\n", ".env")
        report = validate(ex, env)
        mismatches = [r for r in report.results if r.status == "type_mismatch"]
        self.assertEqual(len(mismatches), 1)
        os.unlink(ex)
        os.unlink(env)

    def test_empty_variable(self):
        ex = self._write_temp("# required\nAPI_KEY=\n", ".example")
        env = self._write_temp("API_KEY=\n", ".env")
        report = validate(ex, env)
        empty = [r for r in report.results if r.status == "empty"]
        self.assertEqual(len(empty), 1)
        self.assertEqual(empty[0].severity, "error")
        os.unlink(ex)
        os.unlink(env)

    def test_all_pass(self):
        ex = self._write_temp("FOO=bar\n# type:number\nPORT=8080\n", ".example")
        env = self._write_temp("FOO=bar\nPORT=3000\n", ".env")
        report = validate(ex, env)
        self.assertTrue(report.passed)
        os.unlink(ex)
        os.unlink(env)

    def test_json_output(self):
        ex = self._write_temp("FOO=\n", ".example")
        env = self._write_temp("", ".env")
        report = validate(ex, env)
        output = format_json(report)
        data = json.loads(output)
        self.assertIn("passed", data)
        self.assertIn("results", data)
        os.unlink(ex)
        os.unlink(env)


if __name__ == "__main__":
    unittest.main()
