from django.contrib import messages
from django.shortcuts import redirect, render

from apps.accounts.decorators import owner_required
from apps.accounts.forms import ShopSettingsForm


@owner_required
def index(request):
    """View and update the authenticated owner's shop profile."""
    shop = request.user.shop
    if request.method == 'POST':
        form = ShopSettingsForm(shop, request.user, data=request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Your shop profile has been updated.')
            return redirect('shop:index')
        messages.error(request, 'Please correct the highlighted fields.')
    else:
        form = ShopSettingsForm(shop, request.user)

    return render(
        request,
        'shop/index.html',
        {'form': form, 'owner_profile': shop, 'user_profile': request.user},
    )
