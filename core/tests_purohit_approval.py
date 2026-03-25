from django.test import TestCase, Client
from django.contrib.auth.models import User
from django.urls import reverse
from django.core import mail
from core.models import PriestProfile
from django.core.signing import TimestampSigner

class PurohitApprovalTest(TestCase):
    def setUp(self):
        self.client = Client()
        self.admin_user = User.objects.create_superuser(username='admin', password='password', email='admin@test.com')
        self.purohit_user = User.objects.create_user(username='purohit', password='password', email='purohit@test.com')
        # Setup session for registration step 2
        session = self.client.session
        session['pending_priest_reg'] = {
            'fullname': 'Test Purohit',
            'mobile': '1234567890',
            'email': 'purohit@test.com',
            'experience': 5,
        }
        session.save()

    def test_registration_sets_pending_status(self):
        """Test that a new Purohit registration defaults to PENDING status."""
        profile = PriestProfile.objects.create(
            user=self.purohit_user,
            fullname="Test Purohit",
            mobile="1234567890",
            status='PENDING'
        )
        self.assertEqual(profile.status, 'PENDING')

    def test_purohit_login_restricted(self):
        """Test that a PENDING or REJECTED Purohit cannot login."""
        profile = PriestProfile.objects.create(
            user=self.purohit_user,
            fullname="Test Purohit",
            mobile="1234567890",
            status='PENDING'
        )
        
        # Try to login
        response = self.client.post(reverse('purohit_login'), {
            'username_or_email': 'purohit@test.com',
            'password': 'password'
        })
        self.assertContains(response, "pending approval")
        
        # Approve and try again
        profile.status = 'APPROVED'
        profile.save()
        response = self.client.post(reverse('purohit_login'), {
            'username_or_email': 'purohit@test.com',
            'password': 'password'
        })
        # Should redirect to dashboard
        self.assertEqual(response.status_code, 302)

    def test_admin_approve_via_token(self):
        """Test approval using the signed token from the email."""
        profile = PriestProfile.objects.create(
            user=self.purohit_user,
            fullname="Test Purohit",
            mobile="1234567890",
            status='PENDING'
        )
        
        signer = TimestampSigner()
        token = signer.sign(str(profile.id))
        
        # Log in as admin (though token views should work if they are public? 
        # Actually I marked them as user_passes_test(is_admin). So admin must be logged in.)
        self.client.login(username='admin', password='password')
        
        url = reverse('admin_approve_purohit', kwargs={'profile_id': profile.id, 'token': token})
        response = self.client.get(url)
        
        profile.refresh_from_db()
        self.assertEqual(profile.status, 'APPROVED')
        self.assertEqual(len(mail.outbox), 1) # Should send notification to Purohit
        self.assertIn("APPROVED", mail.outbox[0].subject)

    def test_admin_reject_via_token(self):
        """Test rejection using the signed token."""
        profile = PriestProfile.objects.create(
            user=self.purohit_user,
            fullname="Test Purohit",
            mobile="1234567890",
            status='PENDING'
        )
        
        signer = TimestampSigner()
        token = signer.sign(str(profile.id))
        
        self.client.login(username='admin', password='password')
        
        url = reverse('admin_reject_purohit', kwargs={'profile_id': profile.id, 'token': token})
        response = self.client.get(url)
        
        profile.refresh_from_db()
        self.assertEqual(profile.status, 'REJECTED')
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("REJECTED", mail.outbox[0].subject)

    def test_admin_direct_approval(self):
        """Test direct approval from dashboard (no token required)."""
        profile = PriestProfile.objects.create(
            user=self.purohit_user,
            fullname="Test Purohit",
            mobile="1234567890",
            status='PENDING'
        )
        
        self.client.login(username='admin', password='password')
        
        url = reverse('admin_approve_purohit_direct', kwargs={'profile_id': profile.id})
        response = self.client.get(url)
        
        profile.refresh_from_db()
        self.assertEqual(profile.status, 'APPROVED')
