import re

from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User

from .models import Product, Review


class RegisterForm(UserCreationForm):
    """Регистрация: обычный покупатель или продавец (если заполнен магазин)."""

    email = forms.EmailField(required=False, label='Email')
    shop_name = forms.CharField(
        max_length=120,
        required=False,
        label='Название магазина',
        help_text='Заполните, если регистрируетесь как продавец.',
    )

    class Meta:
        model = User
        fields = ('username', 'email')

    def clean_username(self):
        return self.cleaned_data['username'].strip()


class ProductForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = ('name', 'categories', 'description', 'price', 'stock', 'is_active')
        widgets = {
            'description': forms.Textarea(attrs={'rows': 3}),
        }

    def clean_name(self):
        name = self.cleaned_data.get('name', '').strip()
        if len(name) < 3:
            raise forms.ValidationError('Название должно быть не короче 3 символов.')
        return name

    def clean_price(self):
        price = self.cleaned_data.get('price')
        if price is None or price <= 0:
            raise forms.ValidationError('Цена должна быть больше нуля.')
        if price > 9_999_999:
            raise forms.ValidationError('Слишком большая цена.')
        return price


class ReviewForm(forms.ModelForm):
    class Meta:
        model = Review
        fields = ('rating', 'text')
        widgets = {
            'rating': forms.Select(choices=[(i, f'{i} ★') for i in range(1, 6)]),
            'text': forms.Textarea(attrs={'rows': 3}),
        }

    def clean_text(self):
        text = self.cleaned_data.get('text', '').strip()
        if len(text) < 10:
            raise forms.ValidationError('Отзыв должен быть не короче 10 символов.')
        return text


class CheckoutForm(forms.Form):
    """Форма оформления заказа с проверкой данных."""

    address = forms.CharField(
        max_length=250,
        label='Адрес доставки',
        widget=forms.Textarea(attrs={'rows': 2}),
    )
    phone = forms.CharField(max_length=20, label='Телефон')

    def clean_address(self):
        address = self.cleaned_data.get('address', '').strip()
        if len(address) < 10:
            raise forms.ValidationError('Укажите адрес подробнее (минимум 10 символов).')
        return address

    def clean_phone(self):
        phone = re.sub(r'[^\d+]', '', self.cleaned_data.get('phone', ''))
        if not re.fullmatch(r'\+?\d{10,15}', phone):
            raise forms.ValidationError('Введите телефон в формате +79991234567 (10-15 цифр).')
        return phone
