from datetime import date

from django.contrib import admin
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase
from django.urls import reverse

from app.admin import (AccessLogAdmin, CashRegisterAdmin, CategoryAdmin, ChurchAdmin,
                       CustomUserAdmin, FieldAdmin, NotificationAdmin, ShepherdAdmin,
                       TransactionAdmin, TransactionAdminForm)
from app.models import (AccessLog, CashRegister, Category, Church, Field, Notification, Shepherd,
                        Transaction, User)


class AdminTestBase(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.superuser = User.objects.create_superuser(
            username='superadmin',
            email='superadmin@example.com',
            password='Senha@123',
        )
        self.regular_admin = User.objects.create_user(
            username='admin_comum',
            email='admin_comum@example.com',
            password='Senha@123',
            role='admin',
            first_name='Admin',
            last_name='Comum',
            password_changed=True,
        )
        self.super_request = self.factory.get('/admin/')
        self.super_request.user = self.superuser
        self.regular_request = self.factory.get('/admin/')
        self.regular_request.user = self.regular_admin

        self.field = Field.objects.create(name='Campo Admin')
        self.shepherd = Shepherd.objects.create(name='Pastor Admin')
        self.church = Church.objects.create(
            name='Igreja Admin', shepherd=self.shepherd, field=self.field)
        self.category = Category.objects.create(name='Categoria Admin')
        self.cash_register = CashRegister.objects.create(name='Caixa Admin')
        self.cash_register.categories.add(self.category)
        self.transaction = Transaction.objects.create(
            type='income',
            category=self.category,
            value=100,
            date=date.today(),
            user=self.regular_admin,
            church=self.church,
        )
        self.notification = Notification.objects.create(
            title='Notificação Admin',
            body='Mensagem',
            date=self.transaction.created_at,
        )


class AdminRegistrationTests(AdminTestBase):
    def test_all_models_are_registered(self):
        expected = {
            Field: FieldAdmin,
            Shepherd: ShepherdAdmin,
            Church: ChurchAdmin,
            User: CustomUserAdmin,
            Category: CategoryAdmin,
            CashRegister: CashRegisterAdmin,
            Transaction: TransactionAdmin,
            AccessLog: AccessLogAdmin,
            Notification: NotificationAdmin,
        }
        for model, admin_class in expected.items():
            self.assertIn(model, admin.site._registry)
            self.assertIsInstance(admin.site._registry[model], admin_class)

    def test_superuser_can_access_admin_changelists(self):
        self.client.force_login(self.superuser)
        models = [Field, Shepherd, Church, User, Category, CashRegister,
                  Transaction, AccessLog, Notification]
        for model in models:
            url = reverse(
                f'admin:{model._meta.app_label}_{model._meta.model_name}_changelist')
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, url)


class AdminPermissionTests(AdminTestBase):
    def test_superuser_has_all_permissions(self):
        for model in [Field, Shepherd, Church, User, Category, CashRegister,
                      Transaction, AccessLog, Notification]:
            model_admin = admin.site._registry[model]
            self.assertTrue(model_admin.has_module_permission(self.super_request))
            self.assertTrue(model_admin.has_view_permission(self.super_request))
            self.assertTrue(model_admin.has_add_permission(self.super_request))
            self.assertTrue(model_admin.has_change_permission(self.super_request))
            self.assertTrue(model_admin.has_delete_permission(self.super_request))

    def test_regular_admin_has_no_admin_permissions(self):
        for model in [Field, Shepherd, Church, User, Category, CashRegister,
                      Transaction, AccessLog, Notification]:
            model_admin = admin.site._registry[model]
            self.assertFalse(model_admin.has_module_permission(self.regular_request))
            self.assertFalse(model_admin.has_view_permission(self.regular_request))
            self.assertFalse(model_admin.has_add_permission(self.regular_request))
            self.assertFalse(model_admin.has_change_permission(self.regular_request))
            self.assertFalse(model_admin.has_delete_permission(self.regular_request))

    def test_non_superuser_querysets_are_empty(self):
        transaction_admin = admin.site._registry[Transaction]
        access_log_admin = admin.site._registry[AccessLog]
        self.assertFalse(
            transaction_admin.get_queryset(self.regular_request).exists())
        self.assertFalse(access_log_admin.get_queryset(self.regular_request).exists())
        self.assertTrue(
            transaction_admin.get_queryset(self.super_request).exists())


class AdminDisplayTests(AdminTestBase):
    def test_custom_user_admin_fields_display(self):
        user_admin = admin.site._registry[User]
        self.regular_admin.fields.add(self.field)
        self.assertEqual(user_admin.get_fields_display(self.regular_admin), 'Campo Admin')

    def test_transaction_admin_shepherd_column(self):
        transaction_admin = admin.site._registry[Transaction]
        self.assertEqual(transaction_admin.shepherd(self.transaction), 'Pastor Admin')

    def test_notification_admin_sets_created_by_on_create(self):
        notification_admin = admin.site._registry[Notification]
        new_notification = Notification(
            title='Nova', body='Corpo', date=self.notification.date)
        notification_admin.save_model(
            self.super_request, new_notification, None, change=False)
        self.assertEqual(new_notification.created_by, self.superuser)

        existing_creator = new_notification.created_by
        notification_admin.save_model(
            self.super_request, new_notification, None, change=True)
        self.assertEqual(new_notification.created_by, existing_creator)


class TransactionAdminFormTests(AdminTestBase):
    def test_accepts_valid_proof(self):
        upload = SimpleUploadedFile(
            'comprovante.pdf', b'conteudo', content_type='application/pdf')
        form = TransactionAdminForm(
            data={
                'type': 'income',
                'category': self.category.pk,
                'value': '100.00',
                'date': date.today().strftime('%Y-%m-%d'),
                'user': self.regular_admin.pk,
                'church': self.church.pk,
            },
            files={'proof': upload},
        )
        self.assertTrue(form.is_valid(), form.errors)

    def test_rejects_oversized_proof(self):
        upload = SimpleUploadedFile(
            'comprovante.pdf', b'x' * (1024 * 1024 + 1), content_type='application/pdf')
        form = TransactionAdminForm(
            data={
                'type': 'income',
                'category': self.category.pk,
                'value': '100.00',
                'date': date.today().strftime('%Y-%m-%d'),
                'user': self.regular_admin.pk,
                'church': self.church.pk,
            },
            files={'proof': upload},
        )
        self.assertFalse(form.is_valid())
        self.assertIn('proof', form.errors)
