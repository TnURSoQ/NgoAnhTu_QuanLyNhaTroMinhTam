from django.urls import path
from . import reservation_views as views

urlpatterns=[
    path('dat-phong/',views.owner_list,name='reservation_list'),
    path('dat-phong/<int:pk>/',views.owner_detail,name='reservation_detail'),
    path('dat-phong/<int:pk>/in/',views.booking_print,name='reservation_print'),
    path('dat-phong/<int:pk>/giao-dich/<int:entry_pk>/',views.entry_detail,name='reservation_entry_detail'),
    path('dat-phong/<int:pk>/giao-dich/<int:entry_pk>/in/',views.entry_print,name='reservation_entry_print'),
    path('phong-tro/<int:pk>/dat-ngay/',views.reserve,name='reservation_create'),
    path('tra-cuu-dat-phong/',views.lookup,name='reservation_lookup'),
    path('dat-cho/<uuid:token>/',views.status,name='reservation_status'),
    path('dat-cho/<uuid:token>/trang-thai/',views.payment_status,name='reservation_payment_status'),
    path('dat-cho/<uuid:token>/qr/',views.payment_qr,name='reservation_qr'),
    path('dat-cho/<uuid:token>/huy/',views.cancel,name='reservation_cancel'),
    path('dat-cho/<uuid:token>/doi-ngay/',views.arrival_change,name='reservation_arrival_change'),
    path('dat-cho/<uuid:token>/doi-chieu/',views.deposit_response,name='reservation_deposit_response'),
    path('chinh-sach/',views.policies,name='public_policies'),
]
