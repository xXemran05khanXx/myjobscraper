from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from app.models import Profile
from job_scraper import SKILLS


class SignUpForm(UserCreationForm):
    # the email is the username, so no separate field or custom user model
    username = forms.EmailField(label="Email", max_length=150)

    def clean_username(self):
        email = self.cleaned_data["username"].lower()
        self.cleaned_data["username"] = email
        self.instance.email = email  # password reset looks users up by this field
        return super().clean_username()  # rejects an email already registered


class LoginForm(AuthenticationForm):
    username = forms.CharField(label="Email or username", max_length=150)

    def clean_username(self):
        name = self.cleaned_data["username"]
        # emails are stored in lower case; admin usernames are left as typed
        return name.lower() if "@" in name else name


class ProfileForm(forms.ModelForm):
    # the scraper's skill names, so profiles and jobs can be matched
    skills = forms.MultipleChoiceField(
        choices=[(s, s) for s in SKILLS], widget=forms.CheckboxSelectMultiple, required=False
    )

    class Meta:
        model = Profile
        fields = ["skills", "locations", "mode", "years"]
        labels = {"locations": "Preferred locations (comma separated)", "mode": "Work mode"}
