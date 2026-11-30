
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.models import House, Ownership, Person, Premise
from chat.models import AppealSign, PollOption, PollVote, Post


class ChatTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.premise = Premise.objects.create(house=self.house, number="1", area=60)
        self.user = get_user_model().objects.create_user(username="+79000000501")
        self.person = Person.objects.create(
            full_name="Чат Ч. Ч.", phone="+7 900 000-05-01", phone_normalized="+79000000501", user=self.user
        )
        Ownership.objects.create(premise=self.premise, person=self.person)
        self.staff = get_user_model().objects.create_user(username="chat_staff", password="x", is_staff=True)

    def test_create_message(self):
        self.client.force_login(self.user)
        self.client.post("/my/chat/", {"kind": "message", "title": "Нужен ремонт в подъезде", "text": "Обсудим?"})
        self.assertTrue(Post.objects.filter(title="Нужен ремонт в подъезде").exists())

    def test_poll_vote_unique(self):
        post = Post.objects.create(house=self.house, author=self.person, kind=Post.Kind.POLL, title="Ремонт?")
        first = PollOption.objects.create(post=post, order=1, text="Да")
        second = PollOption.objects.create(post=post, order=2, text="Нет")
        self.client.force_login(self.user)

        self.client.post(f"/my/chat/{post.pk}/vote/", {"option": first.pk})
        self.client.post(f"/my/chat/{post.pk}/vote/", {"option": second.pk})

        self.assertEqual(post.poll_votes.count(), 1)
        self.assertEqual(PollVote.objects.get().option, second)

    def test_appeal_sign_unique(self):
        post = Post.objects.create(house=self.house, author=self.person, kind=Post.Kind.APPEAL,
                                   title="Протечка кровли")
        self.client.force_login(self.user)
        self.client.post(f"/my/chat/{post.pk}/sign/", {"comment": "Поддерживаю"})
        self.client.post(f"/my/chat/{post.pk}/sign/", {"comment": "Ещё раз"})
        self.assertEqual(AppealSign.objects.filter(post=post).count(), 1)

    def test_desk_requires_staff(self):
        post = Post.objects.create(house=self.house, author=self.person, kind=Post.Kind.MESSAGE, title="Тест")
        self.client.force_login(self.user)
        response = self.client.get(reverse("desk_chat"))
        self.assertEqual(response.status_code, 302)

        self.client.force_login(self.staff)
        self.client.post(reverse("desk_chat_post", args=[post.pk]), {"action": "sent"})
        post.refresh_from_db()
        self.assertEqual(post.status, Post.Status.SENT)
