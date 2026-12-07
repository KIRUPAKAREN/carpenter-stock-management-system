document.addEventListener("DOMContentLoaded", () => {
    registerServiceWorker();
    setupPwaInstallPrompt();
    setupTableSearch();
    setupRecordModals();
    setupDocumentBuilders();
});

function registerServiceWorker() {
    if (!("serviceWorker" in navigator)) {
        return;
    }
    window.addEventListener("load", () => {
        navigator.serviceWorker.register("/sw.js").catch((err) => {
            console.warn("Service Worker registration skipped:", err);
        });
    });
}

function setupPwaInstallPrompt() {
    let deferredPrompt = null;
    const installBtn = document.getElementById("pwaInstallBtn");
    if (!installBtn) {
        return;
    }

    const hideInstallButton = () => installBtn.classList.add("d-none");
    const standalone = (
        typeof window.matchMedia === "function"
        && window.matchMedia("(display-mode: standalone)").matches
    ) || navigator.standalone === true;
    if (standalone) {
        hideInstallButton();
        return;
    }

    window.addEventListener("beforeinstallprompt", (event) => {
        event.preventDefault();
        deferredPrompt = event;
        installBtn.classList.remove("d-none");
    });

    window.addEventListener("appinstalled", () => {
        deferredPrompt = null;
        hideInstallButton();
    });

    installBtn.addEventListener("click", async () => {
        if (!deferredPrompt) {
            return;
        }
        deferredPrompt.prompt();
        await deferredPrompt.userChoice;
        deferredPrompt = null;
        hideInstallButton();
    });
}

function setupTableSearch() {
    const searchInputs = document.querySelectorAll("[data-table-search]");
    searchInputs.forEach((input) => {
        const targetId = input.getAttribute("data-table-search");
        const table = document.getElementById(targetId);
        if (!table) {
            return;
        }
        input.addEventListener("input", () => {
            const query = input.value.trim().toLowerCase();
            const rows = table.querySelectorAll("tbody tr[data-searchable]");
            let visibleRows = 0;
            rows.forEach((row) => {
                const text = row.textContent.toLowerCase();
                const matches = query === "" || text.includes(query);
                row.classList.toggle("d-none", !matches);
                if (matches) {
                    visibleRows += 1;
                }
            });
            const noResults = table.querySelector("[data-search-empty]");
            if (noResults) {
                noResults.hidden = query === "" || visibleRows > 0;
            }
            const emptyDirectory = table.querySelector("[data-directory-empty]");
            if (emptyDirectory) {
                emptyDirectory.hidden = query !== "";
            }
        });
    });
}

function setupRecordModals() {
    document.querySelectorAll("[data-record-create], [data-record-edit]").forEach((trigger) => {
        trigger.addEventListener("click", () => {
            const modal = document.getElementById(trigger.dataset.recordTarget);
            const form = modal && modal.querySelector("[data-record-form]");
            if (!form) {
                return;
            }

            const isEdit = trigger.hasAttribute("data-record-edit");
            form.querySelectorAll("[data-record-field]").forEach((field) => {
                const fieldName = field.dataset.recordField;
                if (isEdit) {
                    field.value = trigger.getAttribute(`data-record-${fieldName}`) || "";
                } else if (field.tagName === "SELECT" && field.options.length > 0) {
                    field.selectedIndex = 0;
                } else {
                    field.value = "";
                }
            });
            const deleteBtn = modal.querySelector("[data-record-delete]");
            if (deleteBtn) {
                deleteBtn.hidden = !isEdit;
            }
            modal.querySelector("[data-record-form-title]").textContent = isEdit
                ? `Edit ${trigger.dataset.recordLabel || "record"}`
                : `Add ${trigger.dataset.recordLabel || "record"}`;
        });
    });

    document.querySelectorAll("[data-record-view]").forEach((trigger) => {
        trigger.addEventListener("click", () => {
            const modal = document.getElementById(trigger.dataset.recordTarget);
            if (!modal) {
                return;
            }
            modal.querySelectorAll("[data-record-detail]").forEach((field) => {
                field.textContent = trigger.getAttribute(`data-record-${field.dataset.recordDetail}`) || "—";
            });
        });
    });

    document.querySelectorAll("[data-record-form]").forEach((form) => {
        form.addEventListener("submit", (event) => {
            const submitter = event.submitter;
            if (submitter && submitter.value === "delete") {
                return;
            }
            if (!form.reportValidity()) {
                event.preventDefault();
            }
        });
    });
}

function setupDocumentBuilders() {
    const builders = document.querySelectorAll("[data-document-builder]");
    builders.forEach((builder) => {
        const items = builder.querySelector("[data-document-items]");
        const template = builder.querySelector("[data-line-item-template]");
        const dateInput = builder.querySelector("[data-document-date]");

        if (!items || !template || !dateInput) {
            return;
        }

        const preview = document.querySelector("[data-document-preview]");
        if (!dateInput.value) {
            dateInput.value = getLocalDateValue();
        }

        const draftReference = preview && preview.querySelector("[data-preview-number]");
        if (draftReference && !draftReference.textContent.trim()) {
            draftReference.textContent = createInvoiceDraftReference();
        }

        const update = () => {
            updateDocumentPreview(builder);
            updateLineItemStockHints(builder);
        };

        builder.addEventListener("input", update);
        builder.addEventListener("change", (event) => {
            const productSelect = event.target.closest("[data-item-product]");
            if (productSelect) {
                applyProductSelectionToRow(productSelect);
            }
            update();
        });
        builder.addEventListener("submit", (event) => {
            const submitter = event.submitter;
            if (submitter && submitter.value === "delete") {
                return;
            }
            if (!builder.reportValidity()) {
                event.preventDefault();
            }
        });

        const inventorySearch = builder.querySelector("[data-inventory-search-input]");
        if (inventorySearch) {
            let searchTimer = null;
            inventorySearch.addEventListener("input", () => {
                const query = inventorySearch.value.trim();
                filterDocumentProductOptions(builder, query, null);
                const searchUrl = builder.dataset.productSearchUrl;
                if (!searchUrl) {
                    return;
                }
                window.clearTimeout(searchTimer);
                searchTimer = window.setTimeout(async () => {
                    if (!query) {
                        filterDocumentProductOptions(builder, "", null);
                        return;
                    }
                    try {
                        const res = await fetch(`${searchUrl}?q=${encodeURIComponent(query)}`, {
                            headers: { Accept: "application/json" },
                        });
                        if (res.ok) {
                            const data = await res.json();
                            const matchingIds = new Set((data.results || []).map((p) => String(p.id)));
                            filterDocumentProductOptions(builder, query, matchingIds);
                        }
                    } catch (_err) {
                        // Fallback to local option text filtering already applied above.
                    }
                }, 180);
            });
        }

        builder.querySelector("[data-add-item]").addEventListener("click", () => {
            const row = template.content.firstElementChild.cloneNode(true);
            items.appendChild(row);
            syncDocumentLineItems(builder);
            update();
            row.querySelector("[data-item-description]").focus();
        });

        items.addEventListener("click", (event) => {
            const button = event.target.closest("[data-remove-item]");
            if (!button) {
                return;
            }

            const rows = items.querySelectorAll("[data-line-item]");
            if (rows.length <= 1) {
                return;
            }
            if (!window.confirm("Remove this work item from the draft?")) {
                return;
            }
            button.closest("[data-line-item]").remove();
            syncDocumentLineItems(builder);
            update();
        });

        builder.querySelector("[data-print-document]").addEventListener("click", () => {
            if (!builder.reportValidity()) {
                return;
            }
            update();
            window.print();
        });

        builder.querySelector("[data-reset-document]").addEventListener("click", (event) => {
            if (!window.confirm("Clear all details from this draft?")) {
                event.preventDefault();
                return;
            }
            window.setTimeout(() => {
                items.querySelectorAll("[data-line-item]").forEach((row, index) => {
                    if (index > 0) {
                        row.remove();
                    }
                });
                syncDocumentLineItems(builder);
                dateInput.value = getLocalDateValue();
                update();
            }, 0);
        });

        const shareButton = preview && preview.querySelector("[data-share-invoice]");
        if (shareButton) {
            shareButton.addEventListener("click", () => shareInvoicePdf(builder, preview, shareButton));
        }

        syncDocumentLineItems(builder);
        update();
    });
}

function syncDocumentLineItems(builder) {
    const rows = builder.querySelectorAll("[data-line-item]");
    const totalForms = builder.querySelector("[data-items-total]");
    const fieldDefinitions = [
        ["[data-item-description]", "description", "Work description"],
        ["[data-item-quantity]", "quantity", "Quantity"],
        ["[data-item-rate]", "rate", "Rate"],
    ];

    rows.forEach((row, index) => {
        const productSelect = row.querySelector("[data-item-product]");
        if (productSelect) {
            productSelect.name = `items-${index}-product`;
            productSelect.id = `id_items-${index}-product`;
            productSelect.setAttribute("aria-label", `Inventory product, item ${index + 1}`);
        }
        fieldDefinitions.forEach(([selector, name, label], fieldIndex) => {
            const input = row.querySelector(selector);
            const id = `id_items-${index}-${name}`;
            input.name = `items-${index}-${name}`;
            input.id = id;
            input.setAttribute("aria-label", `${label}, item ${index + 1}`);
            row.querySelectorAll("label")[fieldIndex].htmlFor = id;
        });
        const amount = row.querySelector("[data-item-amount]");
        const amountId = `id_items-${index}-amount`;
        amount.id = amountId;
        row.querySelectorAll("label")[3].htmlFor = amountId;
    });

    if (totalForms) {
        totalForms.value = rows.length;
    }
}

function applyProductSelectionToRow(productSelect) {
    const row = productSelect.closest("[data-line-item]");
    if (!row) {
        return;
    }
    const option = productSelect.selectedOptions[0];
    const descInput = row.querySelector("[data-item-description]");
    const rateInput = row.querySelector("[data-item-rate]");
    if (!option || !option.value) {
        return;
    }
    if (descInput && option.dataset.productName) {
        descInput.value = option.dataset.productName;
    }
    if (rateInput && option.dataset.productPrice !== undefined) {
        rateInput.value = option.dataset.productPrice;
    }
}

function filterDocumentProductOptions(builder, query, matchingIds) {
    const term = query.toLowerCase();
    builder.querySelectorAll("[data-item-product]").forEach((select) => {
        Array.from(select.options).forEach((opt) => {
            if (!opt.value || opt.selected) {
                opt.hidden = false;
                return;
            }
            if (matchingIds) {
                opt.hidden = !matchingIds.has(String(opt.value));
            } else if (!term) {
                opt.hidden = false;
            } else {
                const hay = `${opt.dataset.productName || ""} ${opt.dataset.productSku || ""} ${opt.textContent}`.toLowerCase();
                opt.hidden = !hay.includes(term);
            }
        });
    });
}

function updateLineItemStockHints(builder) {
    const docLabel = builder.dataset.documentLabel || "Invoice";
    const statusSelect = builder.querySelector("[data-invoice-status]");
    const invoiceStatus = statusSelect ? statusSelect.value : "confirmed";

    builder.querySelectorAll("[data-line-item]").forEach((row) => {
        const select = row.querySelector("[data-item-product]");
        const hint = row.querySelector("[data-item-stock-hint]");
        const qtyInput = row.querySelector("[data-item-quantity]");
        if (!select || !hint) {
            return;
        }
        const option = select.selectedOptions[0];
        if (!option || !option.value) {
            hint.hidden = true;
            hint.replaceChildren();
            return;
        }

        const stock = Number(option.dataset.productStock || 0);
        const unit = option.dataset.productUnit || "pcs";
        const sku = option.dataset.productSku || "";
        const imgUrl = option.dataset.productImage || "";
        const qty = Number(qtyInput ? qtyInput.value : 0) || 0;

        hint.hidden = false;
        hint.className = "small d-flex flex-wrap align-items-center gap-2 mt-1";
        hint.replaceChildren();

        if (imgUrl) {
            const thumb = document.createElement("img");
            thumb.src = imgUrl;
            thumb.alt = option.dataset.productName || "Product";
            thumb.width = 20;
            thumb.height = 20;
            thumb.className = "rounded object-fit-cover border";
            hint.appendChild(thumb);
        }

        const baseInfo = document.createElement("span");
        baseInfo.className = "text-muted";
        baseInfo.textContent = `SKU: ${sku} · Available: ${stock} ${unit}`;
        hint.appendChild(baseInfo);

        if (qty > stock) {
            const warn = document.createElement("span");
            if (docLabel === "Quotation") {
                warn.className = "badge text-bg-warning";
                warn.textContent = "Low stock (Quotation won't deduct)";
            } else if (invoiceStatus === "confirmed") {
                warn.className = "badge text-bg-danger";
                warn.textContent = "Insufficient stock for Confirmed invoice";
            } else {
                warn.className = "badge text-bg-secondary";
                warn.textContent = "Draft (stock checked on confirmation)";
            }
            hint.appendChild(warn);
        }
    });
}

function updateDocumentPreview(builder) {
    const items = builder.querySelector("[data-document-items]");
    const previewItems = document.querySelector("[data-preview-items]");
    if (!items || !previewItems) {
        return;
    }

    const invoice = getDocumentSnapshot(builder);

    previewItems.replaceChildren();
    invoice.items.forEach((item) => {
        const tableRow = document.createElement("tr");
        [
            item.description || "—",
            item.quantity.toLocaleString("en-IN", { maximumFractionDigits: 2 }),
            formatCurrency(item.rate),
            formatCurrency(item.amount),
        ].forEach((value, index) => {
            const cell = document.createElement("td");
            cell.textContent = value;
            if (index > 0) {
                cell.classList.add("text-end");
            }
            tableRow.appendChild(cell);
        });
        previewItems.appendChild(tableRow);
    });

    document.querySelector("[data-preview-date]").textContent = invoice.dateLabel;
    document.querySelector("[data-preview-customer]").textContent = invoice.customer || "Customer name";
    const previewNumber = document.querySelector("[data-preview-number]");
    if (previewNumber) {
        previewNumber.textContent = invoice.reference;
    }
    document.querySelector("[data-preview-gst-rate]").textContent = invoice.gstRate.toLocaleString(
        "en-IN",
        { maximumFractionDigits: 2 }
    );
    document.querySelector("[data-preview-subtotal]").textContent = formatCurrency(invoice.subtotal);
    document.querySelector("[data-preview-gst]").textContent = formatCurrency(invoice.gst);
    document.querySelector("[data-preview-discount]").textContent = `−${formatCurrency(invoice.discount)}`;
    document.querySelector("[data-preview-total]").textContent = formatCurrency(invoice.total);
    document.querySelector("[data-preview-notes]").textContent = invoice.notes;
    document.querySelector("[data-preview-notes-wrap]").hidden = !invoice.notes;

    items.querySelectorAll("[data-remove-item]").forEach((button) => {
        button.disabled = invoice.items.length <= 1;
    });
}

function getDocumentSnapshot(builder) {
    const customerField = builder.querySelector("[data-document-customer]");
    const selectedCustomer = customerField.tagName === "SELECT" && customerField.value
        ? customerField.selectedOptions[0]
        : null;
    const customer = selectedCustomer
        ? selectedCustomer.dataset.customerName || selectedCustomer.textContent.trim()
        : customerField.value.trim();
    const customerPhone = selectedCustomer && selectedCustomer.dataset.customerPhone
        ? selectedCustomer.dataset.customerPhone.replace(/\D+/g, "")
        : "";
    const items = Array.from(builder.querySelectorAll("[data-line-item]")).map((row) => {
        const quantity = Number(row.querySelector("[data-item-quantity]").value);
        const rate = Number(row.querySelector("[data-item-rate]").value);
        const safeQuantity = Number.isFinite(quantity) && quantity > 0 ? quantity : 0;
        const safeRate = Number.isFinite(rate) && rate >= 0 ? rate : 0;
        const amount = Math.round(safeQuantity * safeRate * 100) / 100;
        row.querySelector("[data-item-amount]").textContent = formatCurrency(amount);
        return {
            description: row.querySelector("[data-item-description]").value.trim(),
            quantity: safeQuantity,
            rate: safeRate,
            amount,
        };
    });
    const subtotal = Math.round(items.reduce((sum, item) => sum + item.amount, 0) * 100) / 100;
    const gstRate = Math.min(
        100,
        Math.max(0, Number(builder.querySelector("[data-document-gst]").value) || 0)
    );
    const discount = Math.min(
        subtotal,
        Math.max(0, Number(builder.querySelector("[data-document-discount]").value) || 0)
    );
    const taxable = Math.max(0, Math.round((subtotal - discount) * 100) / 100);
    const gst = Math.round(taxable * gstRate) / 100;
    const previewText = (selector) => {
        const element = document.querySelector(selector);
        return element ? element.textContent.trim() : "";
    };
    const dateValue = builder.querySelector("[data-document-date]").value;

    return {
        reference: previewText("[data-preview-number]"),
        date: dateValue,
        dateLabel: dateValue ? new Date(`${dateValue}T00:00:00`).toLocaleDateString("en-IN") : "—",
        customer,
        customerPhone,
        items,
        subtotal,
        gstRate,
        gst,
        discount,
        total: Math.max(0, Math.round((taxable + gst) * 100) / 100),
        notes: builder.querySelector("[data-document-notes]").value.trim(),
        shop: previewText("[data-preview-shop]"),
        address: previewText("[data-preview-address]"),
        phone: previewText("[data-preview-phone]"),
        gstNumber: previewText("[data-preview-gst-number]"),
    };
}

function createInvoiceDraftReference() {
    const now = new Date();
    const date = [
        now.getFullYear(),
        String(now.getMonth() + 1).padStart(2, "0"),
        String(now.getDate()).padStart(2, "0"),
    ].join("");
    const suffix = Math.random().toString(36).slice(2, 7).toUpperCase();
    return `DRAFT-${date}-${suffix}`;
}

async function shareInvoicePdf(builder, preview, button) {
    if (!builder.reportValidity()) {
        return;
    }

    button.disabled = true;
    try {
        const invoice = getDocumentSnapshot(builder);
        const savedPdfUrl = button.dataset.savedPdfUrl;
        const savedPhone = (button.dataset.customerPhone || "").replace(/\D+/g, "");
        if (savedPhone && !invoice.customerPhone) {
            invoice.customerPhone = savedPhone;
        }
        let pdf = null;
        if (savedPdfUrl) {
            const pdfResponse = await fetch(savedPdfUrl, { credentials: "same-origin" });
            if (pdfResponse.ok) {
                pdf = await pdfResponse.blob();
            }
        }
        if (!pdf) {
            pdf = createInvoicePdf(invoice);
        }
        const filename = `invoice-${invoice.reference.replace(/[^a-zA-Z0-9_-]/g, "-")}.pdf`;
        const file = typeof File === "function"
            ? new File([pdf], filename, { type: "application/pdf" })
            : null;
        const message = buildWhatsAppInvoiceMessage(invoice);
        const supportsFileShare = file && typeof navigator.share === "function"
            && typeof navigator.canShare === "function"
            && navigator.canShare({ files: [file] });

        if (supportsFileShare) {
            try {
                await navigator.share({
                    files: [file],
                    title: `Invoice ${invoice.reference}`,
                    text: message,
                });
                showInvoiceShareStatus(
                    preview,
                    "The share sheet closed. Check WhatsApp to confirm what was shared; this app cannot confirm delivery.",
                    "text-success"
                );
            } catch (error) {
                if (error.name === "AbortError") {
                    showInvoiceShareStatus(preview, "Sharing was cancelled. This app did not send the invoice.", "text-muted");
                } else {
                    console.error("Invoice file sharing failed:", error);
                    downloadAndOpenWhatsApp(preview, invoice, pdf, filename, message);
                }
            }
        } else {
            downloadAndOpenWhatsApp(preview, invoice, pdf, filename, message);
        }
    } catch (error) {
        console.error("Invoice PDF generation failed:", error);
        showInvoiceShareStatus(
            preview,
            "The PDF could not be generated in this browser. You can still use Print Invoice.",
            "text-danger"
        );
    } finally {
        button.disabled = false;
    }
}

function buildWhatsAppInvoiceMessage(invoice) {
    const label = String(invoice.reference || "").startsWith("DRAFT-") ? "invoice draft" : "invoice";
    return `Hello ${invoice.customer}, please find ${label} ${invoice.reference} for ${formatCurrency(invoice.total)} from ${invoice.shop}. Thank you.`;
}

function downloadAndOpenWhatsApp(preview, invoice, pdf, filename, message) {
    const fallbackLink = preview.querySelector("[data-whatsapp-fallback-link]");
    const phoneTarget = invoice.customerPhone || "";
    fallbackLink.href = `https://wa.me/${phoneTarget}?text=${encodeURIComponent(message)}`;
    fallbackLink.hidden = false;
    fallbackLink.click();

    const downloadLink = document.createElement("a");
    const objectUrl = URL.createObjectURL(pdf);
    downloadLink.href = objectUrl;
    downloadLink.download = filename;
    downloadLink.hidden = true;
    document.body.appendChild(downloadLink);
    downloadLink.click();
    downloadLink.remove();
    window.setTimeout(() => URL.revokeObjectURL(objectUrl), 60000);

    showInvoiceShareStatus(
        preview,
        `The PDF was downloaded. In WhatsApp, attach ${filename} from Downloads. Delivery requires internet and is not automatic.`,
        "text-warning-emphasis"
    );
}

function showInvoiceShareStatus(preview, message, styleClass) {
    const status = preview.querySelector("[data-share-status]");
    status.className = `small ${styleClass}`;
    status.textContent = message;
    status.hidden = false;
}

function createInvoicePdf(invoice) {
    const pages = renderInvoicePdfPages(invoice);
    const jpegPages = pages.map((canvas) => {
        const base64 = canvas.toDataURL("image/jpeg", 0.9).split(",")[1];
        const binary = atob(base64);
        const bytes = new Uint8Array(binary.length);
        for (let index = 0; index < binary.length; index += 1) {
            bytes[index] = binary.charCodeAt(index);
        }
        return { bytes, width: canvas.width, height: canvas.height };
    });
    return assembleImagePdf(jpegPages);
}

function renderInvoicePdfPages(invoice) {
    const pageWidth = 1275;
    const pageHeight = 1800;
    const margin = 96;
    const pages = [];

    const startPage = (continued) => {
        const canvas = document.createElement("canvas");
        canvas.width = pageWidth;
        canvas.height = pageHeight;
        const context = canvas.getContext("2d");
        if (!context) {
            throw new Error("Canvas is unavailable");
        }
        context.fillStyle = "#ffffff";
        context.fillRect(0, 0, pageWidth, pageHeight);
        context.textBaseline = "top";
        context.fillStyle = "#8b5a2b";
        context.fillRect(margin, 78, 10, 78);
        context.fillStyle = "#231d19";
        context.font = "bold 40px Arial, sans-serif";
        context.fillText(continued ? "INVOICE DRAFT (CONTINUED)" : "INVOICE DRAFT", margin + 32, 78);
        context.font = "bold 30px Arial, sans-serif";
        context.fillText(invoice.shop || "Carpenter Management System", margin + 32, 142);
        context.fillStyle = "#5b636e";
        context.font = "22px Arial, sans-serif";

        let y;
        if (continued) {
            context.fillText(`Draft reference: ${invoice.reference}`, margin + 32, 194);
            context.fillText(`Customer: ${invoice.customer}`, margin + 32, 228, pageWidth - margin * 2 - 32);
            y = 300;
        } else {
            const addressLines = wrapCanvasText(context, invoice.address || " ", pageWidth - margin * 2 - 32, "22px Arial, sans-serif");
            addressLines.forEach((line, index) => {
                context.fillText(line, margin + 32, 194 + index * 30);
            });
            y = 194 + addressLines.length * 30;
            context.fillText(`Phone: ${invoice.phone || "—"}    GSTIN: ${invoice.gstNumber || "—"}`, margin + 32, y);
            y += 52;
            context.fillText(`Draft reference: ${invoice.reference}`, margin + 32, y);
            context.fillText(`Date: ${invoice.dateLabel}`, pageWidth - margin - 290, y);
            y += 50;
            context.fillStyle = "#faf8f5";
            context.fillRect(margin, y, pageWidth - margin * 2, 86);
            context.fillStyle = "#5b636e";
            context.font = "18px Arial, sans-serif";
            context.fillText("PREPARED FOR", margin + 20, y + 14);
            context.fillStyle = "#231d19";
            context.font = "bold 26px Arial, sans-serif";
            context.fillText(invoice.customer, margin + 20, y + 42, pageWidth - margin * 2 - 40);
            y += 116;
        }

        drawPdfTableHeader(context, margin, y, pageWidth - margin * 2);
        pages.push({ canvas, context });
        return { canvas, context, y: y + 58 };
    };

    let page = startPage(false);
    invoice.items.forEach((item) => {
        const descriptionLines = wrapCanvasText(
            page.context,
            item.description || "—",
            585,
            "22px Arial, sans-serif"
        );
        const rowHeight = Math.max(58, descriptionLines.length * 30 + 22);
        if (page.y + rowHeight > pageHeight - 230) {
            page = startPage(true);
        }

        const context = page.context;
        context.fillStyle = "#231d19";
        context.font = "22px Arial, sans-serif";
        descriptionLines.forEach((line, index) => {
            context.fillText(line, margin + 4, page.y + 10 + index * 30, 585);
        });
        context.textAlign = "right";
        context.fillText(item.quantity.toLocaleString("en-IN", { maximumFractionDigits: 2 }), 825, page.y + 10);
        context.fillText(formatCurrency(item.rate), 1010, page.y + 10);
        context.font = "bold 22px Arial, sans-serif";
        context.fillText(formatCurrency(item.amount), pageWidth - margin, page.y + 10);
        context.textAlign = "left";
        context.strokeStyle = "#e5dfd5";
        context.beginPath();
        context.moveTo(margin, page.y + rowHeight);
        context.lineTo(pageWidth - margin, page.y + rowHeight);
        context.stroke();
        page.y += rowHeight;
    });

    const notes = invoice.notes ? wrapCanvasText(
        page.context,
        invoice.notes,
        pageWidth - margin * 2,
        "20px Arial, sans-serif"
    ) : [];
    const finalSectionHeight = 210 + notes.length * 28;
    if (page.y + finalSectionHeight > pageHeight - 120) {
        page = startPage(true);
    }

    const summaryX = pageWidth - margin - 430;
    let summaryY = page.y + 26;
    drawPdfTotal(page.context, "Subtotal", formatCurrency(invoice.subtotal), summaryX, summaryY);
    summaryY += 42;
    drawPdfTotal(
        page.context,
        `GST (${invoice.gstRate.toLocaleString("en-IN", { maximumFractionDigits: 2 })}%)`,
        formatCurrency(invoice.gst),
        summaryX,
        summaryY
    );
    summaryY += 42;
    drawPdfTotal(page.context, "Discount", `-${formatCurrency(invoice.discount)}`, summaryX, summaryY);
    summaryY += 52;
    page.context.strokeStyle = "#8b5a2b";
    page.context.beginPath();
    page.context.moveTo(summaryX, summaryY - 8);
    page.context.lineTo(pageWidth - margin, summaryY - 8);
    page.context.stroke();
    drawPdfTotal(page.context, "TOTAL", formatCurrency(invoice.total), summaryX, summaryY, true);
    summaryY += 62;

    if (notes.length) {
        page.context.fillStyle = "#5b636e";
        page.context.font = "bold 19px Arial, sans-serif";
        page.context.fillText("NOTES", margin, summaryY);
        page.context.fillStyle = "#231d19";
        page.context.font = "20px Arial, sans-serif";
        notes.forEach((line, index) => {
            page.context.fillText(line, margin, summaryY + 30 + index * 28, pageWidth - margin * 2);
        });
        summaryY += 48 + notes.length * 28;
    }
    page.context.fillStyle = "#5b636e";
    page.context.font = "20px Arial, sans-serif";
    page.context.fillText("Thank you for your business.", margin, summaryY + 14);

    pages.forEach((entry, index) => {
        entry.context.fillStyle = "#8b5a2b";
        entry.context.font = "bold 16px Arial, sans-serif";
        entry.context.textAlign = "center";
        entry.context.fillText(`UNSAVED DRAFT  •  Page ${index + 1} of ${pages.length}`, pageWidth / 2, pageHeight - 72);
        entry.context.textAlign = "left";
    });
    return pages.map((entry) => entry.canvas);
}

function drawPdfTableHeader(context, x, y, width) {
    context.fillStyle = "#f5ebe0";
    context.fillRect(x, y, width, 48);
    context.fillStyle = "#5b636e";
    context.font = "bold 17px Arial, sans-serif";
    context.textBaseline = "top";
    context.fillText("WORK DESCRIPTION", x + 4, y + 13);
    context.textAlign = "right";
    context.fillText("QTY", 825, y + 13);
    context.fillText("RATE", 1010, y + 13);
    context.fillText("AMOUNT", x + width, y + 13);
    context.textAlign = "left";
}

function drawPdfTotal(context, label, amount, x, y, emphasize) {
    context.fillStyle = "#231d19";
    context.font = emphasize ? "bold 27px Arial, sans-serif" : "22px Arial, sans-serif";
    context.textBaseline = "top";
    context.textAlign = "left";
    context.fillText(label, x, y);
    context.textAlign = "right";
    context.fillText(amount, x + 430, y);
    context.textAlign = "left";
}

function wrapCanvasText(context, text, maxWidth, font) {
    context.font = font;
    const words = String(text || "—").split(/\s+/);
    const lines = [];
    let line = "";
    words.forEach((word) => {
        const candidate = line ? `${line} ${word}` : word;
        if (line && context.measureText(candidate).width > maxWidth) {
            lines.push(line);
            line = word;
        } else {
            line = candidate;
        }
    });
    if (line) {
        lines.push(line);
    }
    return lines;
}

function assembleImagePdf(pages) {
    const encoder = new TextEncoder();
    const objects = [];
    objects[1] = encoder.encode("<< /Type /Catalog /Pages 2 0 R >>");
    const pageReferences = pages.map((page, index) => `${3 + index * 3} 0 R`).join(" ");
    objects[2] = encoder.encode(`<< /Type /Pages /Kids [${pageReferences}] /Count ${pages.length} >>`);

    pages.forEach((page, index) => {
        const pageObject = 3 + index * 3;
        const imageObject = pageObject + 1;
        const contentObject = pageObject + 2;
        const content = encoder.encode("q 595.28 0 0 841.89 0 0 cm /Im0 Do Q");
        const imageHeader = encoder.encode(
            `<< /Type /XObject /Subtype /Image /Width ${page.width} /Height ${page.height} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${page.bytes.length} >>\nstream\n`
        );
        objects[pageObject] = encoder.encode(
            `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595.28 841.89] /Resources << /XObject << /Im0 ${imageObject} 0 R >> >> /Contents ${contentObject} 0 R >>`
        );
        objects[imageObject] = [imageHeader, page.bytes, encoder.encode("\nendstream")];
        objects[contentObject] = encoder.encode(
            `<< /Length ${content.length} >>\nstream\nq 595.28 0 0 841.89 0 0 cm /Im0 Do Q\nendstream`
        );
    });

    const chunks = [encoder.encode("%PDF-1.4\n%CMS\n")];
    let length = chunks[0].length;
    const offsets = [0];
    for (let number = 1; number < objects.length; number += 1) {
        offsets[number] = length;
        const body = Array.isArray(objects[number]) ? joinBytes(objects[number]) : objects[number];
        const object = joinBytes([
            encoder.encode(`${number} 0 obj\n`),
            body,
            encoder.encode("\nendobj\n"),
        ]);
        chunks.push(object);
        length += object.length;
    }

    const xrefOffset = length;
    let xref = `xref\n0 ${objects.length}\n0000000000 65535 f \n`;
    for (let number = 1; number < objects.length; number += 1) {
        xref += `${String(offsets[number]).padStart(10, "0")} 00000 n \n`;
    }
    xref += `trailer\n<< /Size ${objects.length} /Root 1 0 R >>\nstartxref\n${xrefOffset}\n%%EOF`;
    chunks.push(encoder.encode(xref));
    return new Blob([joinBytes(chunks)], { type: "application/pdf" });
}

function joinBytes(parts) {
    const length = parts.reduce((total, part) => total + part.length, 0);
    const result = new Uint8Array(length);
    let offset = 0;
    parts.forEach((part) => {
        result.set(part, offset);
        offset += part.length;
    });
    return result;
}

function formatCurrency(amount) {
    return new Intl.NumberFormat("en-IN", {
        style: "currency",
        currency: "INR",
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
    }).format(Number.isFinite(amount) ? amount : 0);
}

function getLocalDateValue() {
    const now = new Date();
    now.setMinutes(now.getMinutes() - now.getTimezoneOffset());
    return now.toISOString().slice(0, 10);
}
