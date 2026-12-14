from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Avg, Q
from django.shortcuts import get_object_or_404, redirect, render

from .decorators import seller_required
from .forms import CheckoutForm, ProductForm, RegisterForm, ReviewForm
from .models import Cart, CartItem, Category, Order, OrderItem, Product, Review, Seller


# ---------------- Каталог: поиск и фильтрация ----------------

def index(request):
    products = (
        Product.objects.filter(is_active=True)
        .select_related('seller')
        .prefetch_related('categories')
        .annotate(avg_rating=Avg('reviews__rating'))
    )

    query = request.GET.get('q', '').strip()
    if query:
        products = products.filter(Q(name__icontains=query) | Q(description__icontains=query))

    category_id = request.GET.get('category', '')
    if category_id:
        products = products.filter(categories__id=category_id)

    min_price = request.GET.get('min_price', '')
    if min_price:
        products = products.filter(price__gte=min_price)

    max_price = request.GET.get('max_price', '')
    if max_price:
        products = products.filter(price__lte=max_price)

    rating = request.GET.get('rating', '')
    if rating:
        try:
            products = products.filter(avg_rating__gte=int(rating))
        except (TypeError, ValueError):
            pass

    context = {
        'products': products.distinct(),
        'categories': Category.objects.all(),
        'query': query,
        'category_id': category_id,
        'min_price': min_price,
        'max_price': max_price,
        'rating': rating,
    }
    return render(request, 'shop/index.html', context)


def product_detail(request, pk):
    product = get_object_or_404(Product.objects.select_related('seller'), pk=pk)
    can_review = request.user.is_authenticated and not product.reviews.filter(author=request.user).exists()
    return render(
        request,
        'shop/product_detail.html',
        {
            'product': product,
            'reviews': product.reviews.select_related('author'),
            'review_form': ReviewForm(),
            'can_review': can_review,
        },
    )


# ---------------- Регистрация ----------------

def register(request):
    if request.method == 'POST':
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            shop_name = form.cleaned_data['shop_name'].strip()
            if shop_name:
                Seller.objects.create(user=user, shop_name=shop_name)
            login(request, user)
            messages.success(request, 'Регистрация прошла успешно!')
            return redirect('shop:index')
    else:
        form = RegisterForm()
    return render(request, 'shop/register.html', {'form': form})


# ---------------- Корзина ----------------

@login_required
def add_to_cart(request, pk):
    product = get_object_or_404(Product, pk=pk, is_active=True)
    if product.seller.user_id == request.user.id:
        messages.error(request, 'Нельзя купить товар из собственного магазина.')
        return redirect('shop:product_detail', pk=pk)
    if product.stock <= 0:
        messages.error(request, 'Товара нет в наличии.')
        return redirect('shop:product_detail', pk=pk)

    cart, _ = Cart.objects.get_or_create(user=request.user)
    item, created = CartItem.objects.get_or_create(cart=cart, product=product, defaults={'quantity': 1})
    if not created:
        item.quantity += 1
    if item.quantity > product.stock:
        item.quantity = product.stock
        messages.warning(request, f'В наличии только {product.stock} шт. — количество ограничено.')
    item.save()
    messages.success(request, f'«{product.name}» добавлен в корзину.')
    return redirect('shop:cart')


@login_required
def cart_view(request):
    try:
        cart = request.user.cart
    except Cart.DoesNotExist:
        cart = None
    items = cart.items.select_related('product__seller') if cart else []
    total = sum(item.total_price() for item in items) if cart else 0
    return render(request, 'shop/cart.html', {'items': items, 'total': total})


@login_required
def change_cart_item(request, item_id):
    try:
        quantity = int(request.POST.get('quantity', 1))
    except (TypeError, ValueError):
        quantity = 1
    item = get_object_or_404(CartItem, pk=item_id, cart__user=request.user)
    if quantity <= 0:
        item.delete()
    else:
        item.quantity = min(quantity, item.product.stock)
        item.save()
    return redirect('shop:cart')


# ---------------- Бизнес-процесс: оформление заказа ----------------

@login_required
@transaction.atomic
def checkout(request):
    try:
        cart = request.user.cart
    except Cart.DoesNotExist:
        cart = None
    items = list(cart.items.select_related('product')) if cart else []
    if not items:
        messages.warning(request, 'Корзина пуста.')
        return redirect('shop:cart')

    if request.method == 'POST':
        form = CheckoutForm(request.POST)
        if form.is_valid():
            # Проверяем остатки под блокировкой строк таблицы, чтобы
            # два покупателя не купили один и тот же остаток.
            for item in items:
                product = Product.objects.select_for_update().get(pk=item.product_id)
                if product.stock < item.quantity:
                    messages.error(
                        request,
                        f'«{product.name}»: на складе осталось {product.stock} шт. Корзина обновлена.',
                    )
                    return redirect('shop:cart')

            order = Order.objects.create(
                buyer=request.user,
                address=form.cleaned_data['address'],
                phone=form.cleaned_data['phone'],
            )
            for item in items:
                product = Product.objects.select_for_update().get(pk=item.product_id)
                OrderItem.objects.create(
                    order=order,
                    product=product,
                    seller=product.seller,      # распределение заказа между продавцами
                    product_name=product.name,  # снапшот: цена и название не «поедут»
                    price=product.price,
                    quantity=item.quantity,
                )
                product.stock -= item.quantity
                product.save()

            cart.items.all().delete()
            messages.success(request, f'Заказ №{order.pk} оформлен!')
            return redirect('shop:order_detail', pk=order.pk)
    else:
        form = CheckoutForm()

    total = sum(item.total_price() for item in items)
    return render(request, 'shop/checkout.html', {'form': form, 'items': items, 'total': total})


# ---------------- Заказы покупателя ----------------

@login_required
def my_orders(request):
    orders = request.user.orders.prefetch_related('items').all()
    return render(request, 'shop/orders.html', {'orders': orders})


@login_required
def order_detail(request, pk):
    order = get_object_or_404(Order.objects.prefetch_related('items__product__seller'), pk=pk)
    # Разграничение доступа: покупатель видит свой заказ, продавцы — свои позиции.
    if order.buyer_id != request.user.id and not hasattr(request.user, 'seller'):
        raise PermissionDenied('Вы не можете просматривать этот заказ.')

    groups = {}
    for item in order.items.all():
        groups.setdefault(item.seller, []).append(item)

    return render(
        request,
        'shop/order_detail.html',
        {'order': order, 'groups': groups.items(), 'total': order.total_price()},
    )


# ---------------- Отзывы ----------------

@login_required
def add_review(request, pk):
    product = get_object_or_404(Product, pk=pk)
    if product.reviews.filter(author=request.user).exists():
        messages.error(request, 'Вы уже оставляли отзыв на этот товар.')
        return redirect('shop:product_detail', pk=pk)
    if request.method == 'POST':
        form = ReviewForm(request.POST)
        if form.is_valid():
            Review.objects.create(product=product, author=request.user, **form.cleaned_data)
            messages.success(request, 'Спасибо за отзыв!')
        else:
            for error in form.errors.values():
                messages.error(request, error[0])
    return redirect('shop:product_detail', pk=pk)


@login_required
def delete_review(request, pk):
    review = get_object_or_404(Review, pk=pk, author=request.user)
    product_id = review.product_id
    if request.method == 'POST':
        review.delete()
        messages.success(request, 'Отзыв удалён.')
    return redirect('shop:product_detail', pk=product_id)


# ---------------- Кабинет продавца (CRUD товаров) ----------------

@seller_required
def seller_products(request):
    products = request.user.seller.products.prefetch_related('categories').all()
    return render(request, 'shop/seller_products.html', {'products': products})


@seller_required
def product_create(request):
    if request.method == 'POST':
        form = ProductForm(request.POST)
        if form.is_valid():
            product = form.save(commit=False)
            product.seller = request.user.seller
            product.save()
            form.save_m2m()
            messages.success(request, 'Товар добавлен.')
            return redirect('shop:seller_products')
    else:
        form = ProductForm()
    return render(request, 'shop/product_form.html', {'form': form, 'title': 'Новый товар'})


@seller_required
def product_edit(request, pk):
    # seller=... гарантирует, что продавец не отредактирует чужой товар.
    product = get_object_or_404(Product, pk=pk, seller=request.user.seller)
    if request.method == 'POST':
        form = ProductForm(request.POST, instance=product)
        if form.is_valid():
            form.save()
            messages.success(request, 'Товар обновлён.')
            return redirect('shop:seller_products')
    else:
        form = ProductForm(instance=product)
    return render(request, 'shop/product_form.html', {'form': form, 'title': f'Изменить: {product.name}'})


@seller_required
def product_delete(request, pk):
    product = get_object_or_404(Product, pk=pk, seller=request.user.seller)
    if request.method == 'POST':
        product.delete()
        messages.success(request, 'Товар удалён.')
    return redirect('shop:seller_products')


# ---------------- Заказы продавца ----------------

@seller_required
def seller_orders(request):
    items = (
        OrderItem.objects.filter(seller=request.user.seller)
        .select_related('order')
        .order_by('-order__created_at')
    )
    by_order = {}
    for item in items:
        by_order.setdefault(item.order, []).append(item)
    groups = [(order, order_items, sum(i.total_price() for i in order_items)) for order, order_items in by_order.items()]
    return render(request, 'shop/seller_orders.html', {'groups': groups, 'statuses': Order.STATUS_CHOICES})


@seller_required
def order_change_status(request, pk):
    order = get_object_or_404(Order, pk=pk)
    if not order.items.filter(seller=request.user.seller).exists():
        raise PermissionDenied('В этом заказе нет товаров вашего магазина.')
    if request.method == 'POST':
        new_status = request.POST.get('status')
        if new_status in dict(Order.STATUS_CHOICES):
            order.status = new_status
            order.save()
            messages.success(request, 'Статус заказа обновлён.')
    return redirect('shop:seller_orders')
