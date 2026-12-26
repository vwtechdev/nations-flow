import tempfile
from datetime import date

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from app.models import (CashRegister, Category, Church, Field, Notification, Shepherd, Transaction,
                        User)
from app.views import _cash_register_totals, _paginate_queryset, _parse_filter_date


class ViewTestBase(TestCase):
    def setUp(self):
        self.client = Client(HTTP_HOST='localhost')
        self.field = Field.objects.create(name='Campo View')
        self.shepherd = Shepherd.objects.create(name='Pastor View')
        self.church = Church.objects.create(
            name='Igreja View', shepherd=self.shepherd, field=self.field)
        self.category = Category.objects.create(name='Categoria View')
        self.cash_register = CashRegister.objects.create(
            name='Caixa View',
            start_date=date(2025, 1, 1),
            end_date=date(2027, 12, 31),
        )
        self.cash_register.categories.add(self.category)
        self.user = User.objects.create_user(
            username='admin_view',
            email='admin_view@example.com',
            password='Senha@123',
            role='admin',
            first_name='Admin',
            last_name='View',
            password_changed=True,
        )
        self.transaction = Transaction.objects.create(
            type='income',
            category=self.category,
            value=100,
            date=date.today(),
            user=self.user,
            church=self.church,
        )
        self.notification = Notification.objects.create(
            title='Notificação View',
            body='Mensagem',
            date=self.transaction.created_at,
            created_by=self.user,
        )


class PublicViewSmokeTests(ViewTestBase):
    def test_public_routes_return_success(self):
        for route in ('login', 'health_check', 'pwa_manifest', 'pwa_sw'):
            response = self.client.get(reverse(route))
            self.assertEqual(response.status_code, 200, route)

    def test_protected_route_redirects_anonymous_to_login(self):
        response = self.client.get(reverse('index'))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('login'), response['Location'])


class AuthenticatedViewSmokeTests(ViewTestBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)

    def test_dashboard_and_list_pages(self):
        routes = [
            'index',
            'transaction_list',
            'transaction_create',
            'cash_register_list',
            'cash_register_create',
            'category_list',
            'category_create',
            'church_list',
            'church_create',
            'field_list',
            'field_create',
            'shepherd_list',
            'shepherd_create',
            'user_list',
            'user_create',
            'notification_list',
            'notification_create',
            'access_log_list',
        ]
        for route in routes:
            response = self.client.get(reverse(route))
            self.assertEqual(response.status_code, 200, route)

    def test_detail_and_edit_pages(self):
        routes = [
            ('transaction_view', [self.transaction.pk]),
            ('transaction_edit', [self.transaction.pk]),
            ('cash_register_edit', [self.cash_register.pk]),
            ('category_edit', [self.category.pk]),
            ('church_edit', [self.church.pk]),
            ('field_edit', [self.field.pk]),
            ('shepherd_edit', [self.shepherd.pk]),
            ('user_edit', [self.user.pk]),
            ('notification_edit', [self.notification.pk]),
            ('shepherd_history', [self.church.pk]),
            ('shepherd_history_by_shepherd', [self.shepherd.pk]),
        ]
        for route, args in routes:
            response = self.client.get(reverse(route, args=args))
            self.assertEqual(response.status_code, 200, route)

    def test_transaction_edit_marks_current_proof_for_js_validation(self):
        with tempfile.TemporaryDirectory() as media_root, \
                override_settings(MEDIA_ROOT=media_root):
            self.transaction.proof = SimpleUploadedFile('comprovante.png', b'imagem')
            self.transaction.save()
            response = self.client.get(
                reverse('transaction_edit', args=[self.transaction.pk]))
            self.assertContains(
                response, f'data-current-file="{self.transaction.proof.name}"')

    def test_list_and_ajax_apis(self):
        routes = [
            'transaction_list_api',
            'transaction_summary_api',
            'cash_register_list_api',
            'category_list_api',
            'church_list_api',
            'field_list_api',
            'shepherd_list_api',
            'user_list_api',
            'notification_list_api',
            'access_log_list_api',
            'get_churches',
            'get_today_notifications',
        ]
        for route in routes:
            response = self.client.get(reverse(route))
            self.assertEqual(response.status_code, 200, route)
            self.assertEqual(response['Content-Type'], 'application/json', route)

    def test_parameterized_ajax_apis(self):
        routes = [
            ('churches_by_field_api', [self.field.pk]),
            ('shepherds_by_field_api', [self.field.pk]),
            ('category_info_api', [self.category.pk]),
        ]
        for route, args in routes:
            response = self.client.get(reverse(route, args=args))
            self.assertEqual(response.status_code, 200, route)
            self.assertEqual(response['Content-Type'], 'application/json', route)

    def test_export_routes(self):
        params = {
            'date_from': date.today().replace(day=1).strftime('%Y-%m-%d'),
            'date_to': date.today().strftime('%Y-%m-%d'),
        }
        pdf = self.client.get(reverse('transaction_export_pdf'), params)
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf['Content-Type'], 'application/pdf')
        xlsx = self.client.get(reverse('transaction_export_xlsx'), params)
        self.assertEqual(xlsx.status_code, 200)
        self.assertIn('spreadsheetml', xlsx['Content-Type'])


class ViewHelperTests(ViewTestBase):
    def test_parse_filter_date(self):
        self.assertIsNone(_parse_filter_date(''))
        self.assertIsNone(_parse_filter_date('invalida'))
        self.assertEqual(_parse_filter_date('2026-12-22'), date(2026, 12, 22))
        self.assertEqual(_parse_filter_date(date(2026, 12, 22)), date(2026, 12, 22))

    def test_paginate_queryset(self):
        queryset = Transaction.objects.all()
        request = type('Request', (), {'GET': {'page': '1', 'per_page': '10'}})()
        items, pagination = _paginate_queryset(request, queryset)
        self.assertEqual(list(items), [self.transaction])
        self.assertEqual(pagination['total_items'], 1)
        self.assertEqual(pagination['total_pages'], 1)

    def test_cash_register_totals_respects_period_and_hidden(self):
        queryset = Transaction.objects.filter(pk=self.transaction.pk)
        visible = _cash_register_totals(
            queryset, date_from=date.today(), date_to=date.today())
        self.assertEqual(len(visible), 1)
        self.assertTrue(visible[0]['visible'])
        self.assertEqual(visible[0]['total_income'], 100.0)

        future = date(2030, 1, 1)
        hidden = _cash_register_totals(
            queryset, date_from=future, date_to=future, include_hidden=True)
        self.assertEqual(len(hidden), 1)
        self.assertFalse(hidden[0]['visible'])
        self.assertEqual(hidden[0]['total_income'], 0.0)
        self.assertEqual(_cash_register_totals(
            queryset, date_from=future, date_to=future), [])
