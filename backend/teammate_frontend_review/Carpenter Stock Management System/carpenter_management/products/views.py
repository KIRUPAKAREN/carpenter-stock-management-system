from django.shortcuts import render


def index(request):
    context = {
        'headers': ['SKU', 'Product Name', 'Category', 'Quantity', 'Unit Price'],
        'rows': [],
    }
    return render(request, 'products/index.html', context)
