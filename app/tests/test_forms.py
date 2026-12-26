from datetime import date, timedelta

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import QueryDict
from django.test import TestCase, override_settings

from app.forms import (CashRegisterForm, CategoryCheckboxSelect, CategoryForm, ChangePasswordForm,
                       CheckboxTableWidget, ChurchForm, EmailAuthenticationForm, FieldForm,
                       NotificationForm, ShepherdForm, TransactionForm, UserForm)
from app.models import (CashRegister, Category, Church, Field, Notification, Shepherd, Transaction,
                        User)


class FormBaseTestCase(TestCase):
    def setUp(self):
        self.field = Field.objects.create(name='Campo Teste')
        self.other_field = Field.objects.create(name='Outro Campo')
        self.shepherd = Shepherd.objects.create(name='Pastor Teste')
        self.church = Church.objects.create(
            name='Igreja Teste',
            shepherd=self.shepherd,
            field=self.field,
        )
        self.other_church = Church.objects.create(
            name='Igreja Outro Campo',
            shepherd=self.shepherd,
            field=self.other_field,
        )
        self.category = Category.objects.create(name='Categoria Teste', mandatory_proof=False)
        self.pix_category = Category.objects.create(
            name='Categoria PIX', mandatory_proof=False, is_pix=True)
        self.admin = User.objects.create_user(
            username='admin_teste',
            email='admin_teste@example.com',
            password='Senha@123',
            role='admin',
            first_name='Admin',
            last_name='Teste',
            password_changed=True,
        )


class PublicApiTests(TestCase):
    def test_forms_package_exports_all_public_classes(self):
        expected = [
            CheckboxTableWidget,
            FieldForm,
            ChurchForm,
            UserForm,
            ChangePasswordForm,
            CategoryForm,
            CategoryCheckboxSelect,
            CashRegisterForm,
            TransactionForm,
            EmailAuthenticationForm,
            ShepherdForm,
            NotificationForm,
        ]
        for cls in expected:
            self.assertTrue(isinstance(cls, type))


class FieldFormTests(FormBaseTestCase):
    def test_valid(self):
        form = FieldForm({'name': 'Novo Campo'})
        self.assertTrue(form.is_valid())
        self.assertEqual(form.save().name, 'Novo Campo')

    def test_name_required(self):
        form = FieldForm({'name': ''})
        self.assertFalse(form.is_valid())
        self.assertIn('name', form.errors)


class ChurchFormTests(FormBaseTestCase):
    def test_valid(self):
        form = ChurchForm({
            'name': 'Nova Igreja',
            'address': 'Rua Teste',
            'shepherd': self.shepherd.pk,
            'field': self.field.pk,
        })
        self.assertTrue(form.is_valid())
        church = form.save()
        self.assertEqual(church.field, self.field)
        self.assertEqual(church.shepherd, self.shepherd)

    def test_required_fields(self):
        form = ChurchForm({})
        self.assertFalse(form.is_valid())
        for field_name in ('name', 'shepherd', 'field'):
            self.assertIn(field_name, form.errors)


class UserFormTests(FormBaseTestCase):
    def test_create_user_generates_username_and_default_password(self):
        form = UserForm({
            'first_name': 'João',
            'last_name': 'Silva',
            'email': 'joao@example.com',
            'role': 'treasurer',
            'fields': [self.field.pk],
        })
        self.assertTrue(form.is_valid(), form.errors)
        user = form.save()
        self.assertEqual(user.username, 'joãosilva')
        self.assertTrue(user.check_password(settings.DEFAULT_USER_PASSWORD))
        self.assertFalse(user.password_changed)
        self.assertEqual(list(user.fields.all()), [self.field])

    def test_non_admin_requires_at_least_one_field(self):
        form = UserForm({
            'first_name': 'Maria',
            'last_name': 'Souza',
            'email': 'maria@example.com',
            'role': 'treasurer',
            'fields': [],
        })
        self.assertFalse(form.is_valid())
        self.assertIn('fields', form.errors)

    def test_admin_does_not_require_field(self):
        form = UserForm({
            'first_name': 'Ana',
            'last_name': 'Lima',
            'email': 'ana@example.com',
            'role': 'admin',
            'fields': [],
        })
        self.assertTrue(form.is_valid(), form.errors)

    def test_duplicate_email_is_rejected(self):
        form = UserForm({
            'first_name': 'Outro',
            'last_name': 'Admin',
            'email': self.admin.email,
            'role': 'admin',
            'fields': [],
        })
        self.assertFalse(form.is_valid())
        self.assertIn('email', form.errors)

    def test_edit_keeps_own_email_and_existing_password(self):
        original_password = self.admin.password
        form = UserForm({
            'first_name': 'Admin',
            'last_name': 'Editado',
            'email': self.admin.email,
            'role': 'admin',
            'fields': [],
        }, instance=self.admin)
        self.assertTrue(form.is_valid(), form.errors)
        user = form.save()
        self.assertEqual(user.password, original_password)
        self.assertEqual(user.last_name, 'Editado')


class ChangePasswordFormTests(FormBaseTestCase):
    def test_weak_password_rejected(self):
        form = ChangePasswordForm(self.admin, {
            'new_password1': 'password',
            'new_password2': 'password',
        })
        self.assertFalse(form.is_valid())
        self.assertIn('new_password1', form.errors)

    def test_password_requirements(self):
        invalid_passwords = [
            '12345678',
            'abcdefgh',
            'Abcdefgh',
            'Abcdefg1',
            'Abcdefg!',
        ]
        for password in invalid_passwords:
            form = ChangePasswordForm(self.admin, {
                'new_password1': password,
                'new_password2': password,
            })
            self.assertFalse(form.is_valid(), password)

    def test_mismatched_passwords_rejected(self):
        form = ChangePasswordForm(self.admin, {
            'new_password1': 'Senha@Forte1',
            'new_password2': 'Senha@Forte2',
        })
        self.assertFalse(form.is_valid())
        self.assertIn('new_password2', form.errors)

    def test_valid_password_updates_user(self):
        form = ChangePasswordForm(self.admin, {
            'new_password1': 'Senha@Forte1',
            'new_password2': 'Senha@Forte1',
        })
        self.assertTrue(form.is_valid(), form.errors)
        user = form.save()
        user.refresh_from_db()
        self.assertTrue(user.check_password('Senha@Forte1'))
        self.assertTrue(user.password_changed)


class CategoryFormTests(FormBaseTestCase):
    def test_valid(self):
        form = CategoryForm({'name': 'Nova Categoria', 'is_pix': 'on'})
        self.assertTrue(form.is_valid(), form.errors)
        category = form.save()
        self.assertTrue(category.is_pix)
        self.assertFalse(category.mandatory_proof)

    def test_name_required(self):
        form = CategoryForm({'name': ''})
        self.assertFalse(form.is_valid())
        self.assertIn('name', form.errors)


class CashRegisterFormTests(FormBaseTestCase):
    def test_create_with_period_and_categories(self):
        form = CashRegisterForm({
            'name': 'Caixa Teste',
            'start_date': '2025-12-01',
            'end_date': '2027-01-10',
            'categories': [self.category.pk],
        })
        self.assertTrue(form.is_valid(), form.errors)
        cash_register = form.save()
        self.assertEqual(cash_register.start_date, date(2025, 12, 1))
        self.assertEqual(cash_register.end_date, date(2027, 1, 10))
        self.assertEqual(list(cash_register.categories.all()), [self.category])

    def test_categories_required(self):
        form = CashRegisterForm({
            'name': 'Caixa Sem Categoria',
            'categories': [],
        })
        self.assertFalse(form.is_valid())
        self.assertIn('categories', form.errors)

    def test_duplicate_name_is_rejected_case_insensitive(self):
        CashRegister.objects.create(name='Caixa Duplicado')
        form = CashRegisterForm({
            'name': 'caixa duplicado',
            'categories': [self.category.pk],
        })
        self.assertFalse(form.is_valid())
        self.assertIn('name', form.errors)

    def test_end_date_before_start_date_is_rejected(self):
        form = CashRegisterForm({
            'name': 'Caixa Período Inválido',
            'start_date': '2027-01-10',
            'end_date': '2025-12-01',
            'categories': [self.category.pk],
        })
        self.assertFalse(form.is_valid())
        self.assertIn('end_date', form.errors)

    def test_edit_renders_dates_in_iso_format(self):
        cash_register = CashRegister.objects.create(
            name='Caixa Edit',
            start_date=date(2025, 12, 1),
            end_date=date(2027, 1, 10),
        )
        cash_register.categories.add(self.category)
        form = CashRegisterForm(instance=cash_register)
        self.assertIn('value="2025-12-01"', str(form['start_date']))
        self.assertIn('value="2027-01-10"', str(form['end_date']))

    def test_edit_keeps_inactive_linked_categories_in_queryset(self):
        inactive_category = Category.objects.create(name='Inativa', is_active=False)
        cash_register = CashRegister.objects.create(name='Caixa Inativa')
        cash_register.categories.add(self.category, inactive_category)
        form = CashRegisterForm(instance=cash_register)
        category_ids = set(form.fields['categories'].queryset.values_list('pk', flat=True))
        self.assertIn(inactive_category.pk, category_ids)
        self.assertIn(self.category.pk, category_ids)

    def test_category_checkbox_shows_pix_badge(self):
        form = CashRegisterForm()
        html = str(form['categories'])
        self.assertIn('Categoria PIX', html)
        self.assertIn('PIX</span>', html)


class TransactionFormTests(FormBaseTestCase):
    def _base_data(self, **overrides):
        data = {
            'type': 'income',
            'desc': 'Transação teste',
            'category': self.category.pk,
            'value': '100.00',
            'date': date.today().strftime('%Y-%m-%d'),
            'field': self.field.pk,
            'church': self.church.pk,
        }
        data.update(overrides)
        return data

    def test_valid_new_transaction(self):
        form = TransactionForm(self._base_data(), user=self.admin)
        self.assertTrue(form.is_valid(), form.errors)
        transaction = form.save(commit=False)
        transaction.user = self.admin
        transaction.save()
        self.assertEqual(transaction.value, 100)
        self.assertEqual(transaction.church, self.church)

    def test_value_must_be_positive(self):
        form = TransactionForm(self._base_data(value='0'), user=self.admin)
        self.assertFalse(form.is_valid())
        self.assertIn('value', form.errors)

    def test_date_cannot_be_in_the_future(self):
        future = (date.today() + timedelta(days=1)).strftime('%Y-%m-%d')
        form = TransactionForm(self._base_data(date=future), user=self.admin)
        self.assertFalse(form.is_valid())
        self.assertIn('date', form.errors)

    def test_field_is_required(self):
        form = TransactionForm(self._base_data(field=''), user=self.admin)
        self.assertFalse(form.is_valid())

    def test_church_must_belong_to_field(self):
        form = TransactionForm(
            self._base_data(church=self.other_church.pk), user=self.admin)
        self.assertFalse(form.is_valid())

    def test_mandatory_proof_is_required(self):
        mandatory_category = Category.objects.create(
            name='Com Comprovante', mandatory_proof=True)
        form = TransactionForm(
            self._base_data(category=mandatory_category.pk), user=self.admin)
        self.assertFalse(form.is_valid())
        self.assertIn('proof', form.errors)

    def test_invalid_proof_extension_is_rejected(self):
        upload = SimpleUploadedFile('comprovante.txt', b'conteudo', content_type='text/plain')
        form = TransactionForm(
            self._base_data(), {'proof': upload}, user=self.admin)
        self.assertFalse(form.is_valid())
        self.assertIn('proof', form.errors)

    def test_oversized_proof_is_rejected(self):
        upload = SimpleUploadedFile(
            'comprovante.pdf', b'x' * (1024 * 1024 + 1), content_type='application/pdf')
        form = TransactionForm(
            self._base_data(), {'proof': upload}, user=self.admin)
        self.assertFalse(form.is_valid())
        self.assertIn('proof', form.errors)

    def test_treasurer_sees_only_own_fields_and_no_reminder(self):
        treasurer = User.objects.create_user(
            username='tesoureiro',
            email='tesoureiro@example.com',
            password='Senha@123',
            role='treasurer',
            first_name='Tesoureiro',
            last_name='Teste',
        )
        treasurer.fields.add(self.field)
        form = TransactionForm(user=treasurer)
        self.assertEqual(list(form.fields['field'].queryset), [self.field])
        self.assertNotIn('create_reminder', form.fields)

    def test_edit_sets_iso_date_initial(self):
        transaction = Transaction.objects.create(
            type='income',
            category=self.category,
            value=100,
            date=date(2025, 12, 5),
            user=self.admin,
            church=self.church,
        )
        form = TransactionForm(instance=transaction, user=self.admin)
        self.assertEqual(form.initial['date'], '2025-12-05')
        self.assertIn('value="2025-12-05"', str(form['date']))

    def test_edit_mandatory_proof_with_existing_file_is_valid(self):
        import tempfile

        with tempfile.TemporaryDirectory() as media_root, \
                override_settings(MEDIA_ROOT=media_root):
            mandatory_category = Category.objects.create(
                name='Com Comprovante', mandatory_proof=True)
            transaction = Transaction.objects.create(
                type='income',
                category=mandatory_category,
                value=100,
                date=date.today(),
                user=self.admin,
                church=self.church,
                proof=SimpleUploadedFile('comprovante.png', b'imagem'),
            )
            form = TransactionForm(
                self._base_data(category=mandatory_category.pk),
                {},
                instance=transaction,
                user=self.admin,
            )
            self.assertTrue(form.is_valid(), form.errors)
            saved = form.save()
            self.assertTrue(saved.proof)

    def test_edit_changing_to_mandatory_category_without_proof_is_invalid(self):
        transaction = Transaction.objects.create(
            type='income',
            category=self.category,
            value=100,
            date=date.today(),
            user=self.admin,
            church=self.church,
        )
        mandatory_category = Category.objects.create(
            name='Com Comprovante', mandatory_proof=True)
        form = TransactionForm(
            self._base_data(category=mandatory_category.pk),
            {},
            instance=transaction,
            user=self.admin,
        )
        self.assertFalse(form.is_valid())
        self.assertIn('proof', form.errors)


class EmailAuthenticationFormTests(FormBaseTestCase):
    @override_settings(DEBUG=True)
    def test_dev_has_no_captcha_field(self):
        form = EmailAuthenticationForm()
        self.assertNotIn('captcha', form.fields)
        self.assertEqual(form.fields['username'].label, 'Email')
        self.assertEqual(form.fields['password'].label, 'Senha')

    @override_settings(DEBUG=False)
    def test_production_adds_captcha_field(self):
        form = EmailAuthenticationForm()
        self.assertIn('captcha', form.fields)

    @override_settings(DEBUG=True)
    def test_clean_username_returns_email(self):
        form = EmailAuthenticationForm(data={
            'username': self.admin.email,
            'password': 'Senha@123',
        })
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['username'], self.admin.email)


class ShepherdFormTests(FormBaseTestCase):
    def test_valid(self):
        form = ShepherdForm({'name': 'Novo Pastor'})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().name, 'Novo Pastor')

    def test_name_required(self):
        form = ShepherdForm({'name': ''})
        self.assertFalse(form.is_valid())
        self.assertIn('name', form.errors)


class NotificationFormTests(FormBaseTestCase):
    def _base_data(self, **overrides):
        data = {
            'title': 'Aviso',
            'body': 'Mensagem de teste',
            'date': '2026-12-22T10:00',
            'repeat_frequency': 'none',
        }
        data.update(overrides)
        return data

    def test_repeat_requires_frequency(self):
        form = NotificationForm(self._base_data(repeat='on', repeat_frequency='none'))
        self.assertFalse(form.is_valid())
        self.assertIn('repeat_frequency', form.errors)

    def test_not_repeat_forces_none_frequency(self):
        form = NotificationForm(self._base_data(repeat_frequency='daily'))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['repeat_frequency'], 'none')

    def test_valid_repeat(self):
        form = NotificationForm(self._base_data(repeat='on', repeat_frequency='daily'))
        self.assertTrue(form.is_valid(), form.errors)
        notification = form.save(commit=False)
        notification.save()
        self.assertTrue(notification.repeat)
        self.assertEqual(notification.repeat_frequency, 'daily')

    def test_edit_formats_date_for_datetime_local(self):
        from django.utils import timezone
        notification = Notification.objects.create(
            title='Existente',
            body='Mensagem',
            date=timezone.make_aware(
                timezone.datetime(2026, 12, 22, 10, 30)
            ),
        )
        form = NotificationForm(instance=notification)
        self.assertEqual(form.initial['date'], '2026-12-22T10:30')


class WidgetTests(FormBaseTestCase):
    def test_checkbox_table_widget_renders_checked_fields(self):
        widget = CheckboxTableWidget()
        html = widget.render('fields', [self.field.pk])
        self.assertIn(self.field.name, html)
        self.assertIn(self.other_field.name, html)
        self.assertIn(f'value="{self.field.pk}" checked', html)

    def test_checkbox_table_widget_value_from_datadict(self):
        widget = CheckboxTableWidget()
        data = QueryDict('', mutable=True)
        data.setlist('fields', [str(self.field.pk), str(self.other_field.pk)])
        self.assertEqual(
            widget.value_from_datadict(data, {}, 'fields'),
            [self.field.pk, self.other_field.pk],
        )
        self.assertEqual(
            widget.value_from_datadict({'fields': [self.field.pk]}, {}, 'fields'),
            [self.field.pk],
        )
        self.assertEqual(widget.value_from_datadict({'fields': []}, {}, 'fields'), [])
