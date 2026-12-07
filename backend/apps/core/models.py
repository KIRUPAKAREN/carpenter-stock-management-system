from django.db import models


class TimeStampedModel(models.Model):
    """Abstract base model adding automatic created and updated timestamps."""

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class ShopScopedQuerySet(models.QuerySet):
    """QuerySet helper that enforces fail-closed filtering by shop."""

    def for_shop(self, shop):
        if shop is None:
            return self.none()
        shop_id = shop.pk if hasattr(shop, 'pk') else shop
        if shop_id is None:
            return self.none()
        return self.filter(shop_id=shop_id)


class ShopScopedManager(models.Manager.from_queryset(ShopScopedQuerySet)):
    """Default manager exposing .for_shop(shop) on all shop-owned models."""


class ShopOwnedModel(TimeStampedModel):
    """Abstract base model for every tenant-scoped entity belonging to a Shop."""

    shop = models.ForeignKey(
        'shops.Shop',
        on_delete=models.PROTECT,
        related_name='%(app_label)s_%(class)s_items',
        db_index=True,
    )

    objects = ShopScopedManager()

    class Meta:
        abstract = True
