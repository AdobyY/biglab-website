from django import forms

from .copy import newsletter_copy


class NewsletterSignupForm(forms.Form):
    email = forms.EmailField(max_length=254, widget=forms.EmailInput(attrs={"autocomplete": "email"}))
    category = forms.ChoiceField(widget=forms.RadioSelect)

    def __init__(self, *args, language, **kwargs):
        kwargs.setdefault("label_suffix", "")
        super().__init__(*args, **kwargs)
        copy = newsletter_copy(language)
        email = self.fields["email"]
        email.label = copy["email"]
        email.error_messages.update(required=copy["invalid_email"], invalid=copy["invalid_email"])
        category = self.fields["category"]
        category.label = copy["category"]
        category.choices = [("all", copy["all"]), ("publications", copy["publications"])]
        category.error_messages.update(required=copy["invalid_choice"], invalid_choice=copy["invalid_choice"])
        self.initial["category"] = "all"

    def clean_email(self):
        return self.cleaned_data["email"].lower()
