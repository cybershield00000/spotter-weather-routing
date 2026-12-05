from django.urls import path

from planner.api import views

urlpatterns = [
    path('health/', views.health, name='health'),
    path('plan/', views.plan, name='plan'),
]
