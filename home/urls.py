from django.urls import path

from home import views, views_pitch, views_story

app_name = 'home'
urlpatterns = [
    # Home Page
    path('', views.home, name='homepage'),
    path('home/', views.home, name='home_page'),  # the attnd. logo: always the home page, signed in or not
    path('privacy/', views.privacy, name='privacy'),
    path('brand/', views.brand_public, name='brand'),
    path('bot/', views.bot, name='bot'),  # who AttndBot is (the AI import's crawler user agent links here)  # the public brand center (batch 7)
    # Onboarding (Nov 21, 2026): the composer, the page's anonymous counts, "Happening near you", Claim it
    path('start/', views.start, name='start'),
    path('home/m/', views.metric, name='metric'),
    path('home/j/', views.journey_beacon, name='journey_beacon'),  # the visitor's journey (journey.js)
    path('home/near/', views.near, name='near'),
    path('claim/<str:event_code>/', views.claim, name='claim'),
    # See it work (Dec 2, 2026): the story, the remote-control demo (home/sandbox.py), the embed widget
    path('see-it-work/', views_story.see_it_work, name='see_it_work'),
    path('see-it-work/sandbox/', views_story.sandbox_start, name='sandbox_start'),
    path('see-it-work/sandbox/do/', views_story.sandbox_action, name='sandbox_action'),
    path('see-it-work/sandbox/state/', views_story.sandbox_state, name='sandbox_state'),
    path('see-it-work/sandbox/qr.svg', views_story.sandbox_qr, name='sandbox_qr'),
    path('see-it-work/build/<uuid:job_id>/', views_story.story_build, name='story_build'),
    path('embed/<str:event_code>/', views_story.embed, name='embed'),
    # The clickable prototype and per-prospect pitch pages (Dec 3, 2026; home/views_pitch.py)
    path('see-it-work/try/', views_pitch.try_prototype, name='try_prototype'),
    path('see-it-work/try/<str:app>/<str:screen>.webp', views_pitch.try_image, name='try_image'),
    path('for/<str:token>/', views_pitch.pitch_page, name='pitch_page'),
    path('for/<str:token>/m/', views_pitch.pitch_metric, name='pitch_metric'),
]
