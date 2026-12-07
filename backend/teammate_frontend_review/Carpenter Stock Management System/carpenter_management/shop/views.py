from django.contrib import messages
from django.shortcuts import redirect, render

from accounts.decorators import owner_required
from accounts.forms import ShopSettingsForm


@owner_required
def index(request):
    owner_profile = request.user.owner_profile
    user_profile = request.user.profile
    if request.method == 'POST':
        form = ShopSettingsForm(
            owner_profile,
            user_profile,
            data=request.POST,
        )
        if form.is_valid():
            form.save()
            messages.success(request, 'Your shop profile has been updated.')
            return redirect('shop:index')
        messages.error(request, 'Please correct the highlighted fields.')
    else:
        form = ShopSettingsForm(owner_profile, user_profile)

    return render(
        request,
        'shop/index.html',
        {'form': form, 'owner_profile': owner_profile, 'user_profile': user_profile},
    )
