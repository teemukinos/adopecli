"""Job replies stay small, and text fonts are checked at submit instead of in the worker."""
import contextlib
import io
import json
import tempfile
import unittest

from studio_runtime import animate_scene, descriptors, interface_engine, interface_scene, mcp
from studio_runtime.store import Store, job_summary

TEXT = {'name': 'title', 'type': 'text', 'x': 0, 'y': 0, 'width': 200, 'height': 40,
        'text': 'Hello', 'font_family': 'Inter', 'font_style': 'Regular', 'font_size': 24, 'color': '#202321'}


def scene(**text):
    return {'title': 'Fonts', 'nodes': [{**TEXT, **text}]}


def cli(state, *args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        from studio_runtime.__main__ import main
        code = main(['--state', state, *args], product='dobe')
    return code, out.getvalue(), err.getvalue()


class JobSummary(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.store = Store(self.dir.name)
        self.project = self.store.create_project('local', 'p')['id']
        # A big request, like a 300-node design.
        self.parameters = {'title': 'Big', 'nodes': [{**TEXT, 'name': f'n{i}', 'text': 'x' * 200} for i in range(300)]}
        self.job = self.store.submit('local', self.project, 'interface.create', self.parameters, 'key')

    def tearDown(self):
        self.dir.cleanup()

    def test_summary_drops_only_the_request(self):
        summary = job_summary(self.job)
        self.assertNotIn('request', summary)
        self.assertEqual(set(summary) - {'request_bytes'}, set(self.job) - {'request'})
        for key in ('id', 'state', 'result_revision', 'operation', 'project', 'error'):
            self.assertIn(key, summary)
        self.assertGreater(summary['request_bytes'], 60_000)
        self.assertLess(len(json.dumps(summary)), 1_000)

    def test_mcp_get_job_is_small_unless_full(self):
        small = mcp.invoke(self.store, 'studio_get_job', {'job': self.job['id']})
        self.assertNotIn('request', small)
        self.assertEqual(small['state'], 'queued')
        full = mcp.invoke(self.store, 'studio_get_job', {'job': self.job['id'], 'full': True})
        self.assertEqual(full['request']['parameters'], self.parameters)
        self.assertNotIn('request', mcp.invoke(self.store, 'studio_cancel_job', {'job': self.job['id']}))

    def test_cli_job_is_small_unless_full(self):
        code, out, _ = cli(self.dir.name, 'job', self.job['id'])
        self.assertEqual(code, 0)
        self.assertNotIn('request', json.loads(out))
        code, out, _ = cli(self.dir.name, 'job', self.job['id'], '--full')
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)['request']['parameters'], self.parameters)

    def test_mcp_get_job_schema_offers_full(self):
        tool = next(t for t in mcp.public_tools_for('dobe', True) if t['name'] == 'dope_get_job')
        self.assertEqual(tool['inputSchema']['properties']['full']['type'], 'boolean')


class InterfaceFonts(unittest.TestCase):
    def test_bundled_face_is_accepted(self):
        interface_scene.validate(scene(font_family='Inter', font_style='SemiBold'))
        interface_scene.validate(scene(font_family='Montserrat', font_style='Medium'))

    def test_unknown_family_lists_the_families(self):
        with self.assertRaises(ValueError) as caught:
            interface_scene.validate(scene(font_family='Geist', font_style='Medium'))
        message = str(caught.exception)
        self.assertIn("'Geist' is not bundled", message)
        self.assertIn("'title'", message)
        for family in ('Inter', 'Roboto', 'Montserrat'):
            self.assertIn(family, message)

    def test_unknown_style_lists_that_familys_styles(self):
        with self.assertRaises(ValueError) as caught:
            interface_scene.validate(scene(font_family='Inter', font_style='Medium'))
        self.assertIn("Inter has no 'Medium' style; use one of: Regular, Italic, SemiBold, Bold", str(caught.exception))

    def test_catalog_matches_the_qualified_engine(self):
        import pathlib
        catalog = json.loads(pathlib.Path(interface_scene.__file__).with_name('interface_fonts.json').read_text())
        self.assertEqual(catalog['engine_version'], interface_engine.VERSION,
                         'regenerate interface_fonts.json with engines/generate_interface_fonts.py')
        self.assertTrue(all(styles for styles in catalog['families'].values()))

    def test_describe_lists_the_fonts(self):
        described = descriptors.describe('interface.create')
        self.assertEqual(described['fonts'], interface_scene.FONTS)
        text = json.dumps(described['parameters'])
        self.assertIn('"enum": ' + json.dumps(list(interface_scene.FONTS)), text)
        # describe must not change the cached descriptor.
        self.assertNotIn('enum": ["BIZ', json.dumps(descriptors._entries()['interface.create']['parameters']))

    def test_submit_refuses_an_unknown_font_before_storing_the_job(self):
        with tempfile.TemporaryDirectory() as state:
            store = Store(state)
            project = store.create_project('local', 'p')['id']
            with self.assertRaises(ValueError):
                mcp.invoke(store, 'studio_submit_job', {'project': project, 'operation': 'interface.create',
                                                        'parameters': scene(font_family='Geist'), 'idempotency_key': 'k'})
            self.assertFalse(store.has_job_key('local', project, 'k'))


class AnimateFonts(unittest.TestCase):
    def node(self, font):
        return {'name': 'label', 'type': 'text', 'x': 0, 'y': 0, 'text': 'Hi', 'font': font, 'size': 24, 'color': '#ffffff'}

    def check(self, font):
        description = descriptors.describe('animate.create')
        document = json.loads(json.dumps(description['example']))
        document['scenes'][0]['layers'][0]['keyframes'][0]['objects'].append(self.node(font))
        from studio_runtime import capabilities
        capabilities.validate('animate.create', document, None)

    def test_bundled_family_is_accepted_like_the_engine_matches_it(self):
        self.check('Inter')
        self.check(' source serif 4 ')

    def test_unknown_family_is_refused_with_the_families(self):
        with self.assertRaises(ValueError) as caught:
            self.check('Geist')
        self.assertIn("'Geist' is not bundled", str(caught.exception))
        self.assertIn('Liberation Mono', str(caught.exception))

    def test_describe_lists_the_faces(self):
        fonts = descriptors.describe('animate.create')['fonts']
        self.assertEqual(sorted(fonts), animate_scene.bundled_families())
        self.assertIn('Bold Italic', fonts['Liberation Serif'])


if __name__ == '__main__':
    unittest.main()
