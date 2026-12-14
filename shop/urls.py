from django.urls import path

from . import views

app_name = 'shop'

urlpatterns = [
    path('', views.index, name='index'),
    path('product/<int:pk>/', views.product_detail, name='product_detail'),
    path('product/<int:pk>/review/', views.add_review, name='add_review'),
    path('review/<int:pk>/delete/', views.delete_review, name='delete_review'),

    path('cart/', views.cart_view, name='cart'),
    path('cart/add/<int:pk>/', views.add_to_cart, name='add_to_cart'),
    path('cart/item/<int:item_id>/', views.change_cart_item, name='change_cart_item'),
    path('checkout/', views.checkout, name='checkout'),

    path('orders/', views.my_orders, name='my_orders'),
    path('orders/<int:pk>/', views.order_detail, name='order_detail'),

    path('register/', views.register, name='register'),

    path('seller/products/', views.seller_products, name='seller_products'),
    path('seller/products/new/', views.product_create, name='product_create'),
    path('seller/products/<int:pk>/edit/', views.product_edit, name='product_edit'),
    path('seller/products/<int:pk>/delete/', views.product_delete, name='product_delete'),
    path('seller/orders/', views.seller_orders, name='seller_orders'),
    path('seller/orders/<int:pk>/status/', views.order_change_status, name='order_change_status'),
]
