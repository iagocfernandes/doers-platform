"""Catalog browsing is broad, scoped and incapable of authorizing suggestions."""
import unittest
from uuid import uuid4
import httpx

from backend import test_tenant_integrations as fixtures
from backend.integration_catalog_data import CATALOG_CATEGORIES, SUGGESTIONS, suggested_catalog
from backend.tenant_integrations import ComposioConnectStore, public_catalog, toolkit_metadata
from backend.operations import BrokerError


class CatalogSuggestionTests(unittest.TestCase):
    def test_broad_directory_and_all_areas_without_connection_capabilities(self):
        self.assertGreaterEqual(len(SUGGESTIONS), 80)
        identifiers, cursor = [], None
        while True:
            page = suggested_catalog(fixtures.SCOPE, cursor=cursor)
            projected = public_catalog(dict(zip(('organization_id', 'agent_id', 'profile_id'), fixtures.SCOPE), **page), fixtures.SCOPE, 'owner')
            self.assertLessEqual(len(projected['items']), 24)
            self.assertTrue(all(not row['can_connect'] and row['suggested'] for row in projected['items']))
            identifiers.extend(row['id'] for row in projected['items'])
            cursor = projected['next_cursor']
            if not cursor:
                break
        self.assertEqual(len(identifiers), len(set(identifiers)))
        self.assertEqual(len(identifiers), len(SUGGESTIONS))
        for category in CATALOG_CATEGORIES:
            with self.subTest(category=category):
                page = suggested_catalog(fixtures.SCOPE, category=category)
                self.assertTrue(page['items'])
                self.assertTrue(all(category in row['categories'] for row in page['items']))

    def test_cursor_bound_to_filters_and_exact_identity(self):
        cursor = suggested_catalog(fixtures.SCOPE)['next_cursor']
        for scope, query, category in ((fixtures.SCOPE, 'gmail', ''), (fixtures.SCOPE, '', 'finance'),
                                       ((str(uuid4()), fixtures.SCOPE[1], fixtures.SCOPE[2]), '', '')):
            with self.assertRaises(ValueError):
                suggested_catalog(scope, query, cursor, category)
        with self.assertRaises(ValueError):
            suggested_catalog(fixtures.SCOPE, category='untrusted')

    def test_category_metadata_is_bounded_and_urls_are_not_projected(self):
        value = fixtures.toolkit('github')
        value['meta'] = {'categories': [{'id': 'developer-tools', 'name': 'Developer tools'}], 'logo': 'https://untrusted.example'}
        metadata = toolkit_metadata(value, upstream=True)
        self.assertEqual(metadata['categories'], ['developer-tools'])
        self.assertNotIn('logo', metadata)
        value['meta']['categories'] = ['x'] * 33
        with self.assertRaises(ValueError):
            toolkit_metadata(value, upstream=True)


class CatalogProviderAreaTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.ComposioCatalogTests('runTest')
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.addCleanup(self.fixture.tearDown)
        self.calls = []
        def upstream(request):
            self.calls.append(request)
            if request.url.path.endswith('/toolkits/categories'):
                return httpx.Response(200, json={'items': [
                    {'id': 'provider-finance-id', 'name': 'Finance & Accounting'},
                    {'id': 'provider-design-id', 'name': 'Design & Creative Tools'}]})
            return self.fixture.upstream(request)
        self.store = ComposioConnectStore(':memory:', fixtures.SCOPE, api_key='FIXTURE', transport=httpx.MockTransport(upstream))
        self.addCleanup(self.store.close)

    def test_current_provider_ids_cache_and_category_bound_pagination(self):
        first = self.store.catalog(category='finance')
        listing = self.calls[-1]
        self.assertEqual(listing.url.params['category'], 'provider-finance-id')
        self.assertEqual(listing.url.params['sort_by'], 'usage')
        self.assertEqual(self.store.catalog(category='finance'), first)
        self.assertEqual(len(self.calls), 2)
        with self.assertRaises(BrokerError):
            self.store.catalog(cursor=first['next_cursor'], category='design')
        self.store.catalog(cursor=first['next_cursor'], category='finance')
        self.store.catalog(category='design')
        self.assertEqual(self.calls[-1].url.params['category'], 'provider-design-id')
        self.assertEqual(sum(request.url.path.endswith('/categories') for request in self.calls), 1)
        self.assertTrue(all(request.method == 'GET' for request in self.calls))

    def test_missing_category_never_returns_an_unfiltered_page(self):
        with self.assertRaises(BrokerError) as raised:
            self.store.catalog(category='hr')
        self.assertEqual(raised.exception.code, 'integration_catalog_unavailable')
        self.assertEqual(len(self.calls), 1)


class CatalogAreaAPITests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.IntegrationAPI('runTest')
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.addCleanup(self.fixture.tearDown)

    def test_category_forwarding_validation_and_scope(self):
        base = self.fixture
        path = base.path + '/catalog' + base.query
        result = base.client.get(path + '&category=finance', headers=base.headers)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(base.calls[-1][-1]['category'], 'finance')
        self.assertEqual(base.calls[-1][-1]['profile_id'], 'default')
        count = len(base.calls)
        result = base.client.get(path + '&category=unknown', headers=base.headers)
        self.assertEqual(result.status_code, 400)
        self.assertEqual(len(base.calls), count)
