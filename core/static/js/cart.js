(function () {
    const storageKey = 'elCamaronCrudoCart';
    let lastQuote = null;
    let isAuthenticatedUser = false;

    function getCookie(name) {
        let cookieValue = null;
        if (document.cookie && document.cookie !== '') {
            const cookies = document.cookie.split(';');
            for (let i = 0; i < cookies.length; i++) {
                const cookie = cookies[i].trim();
                if (cookie.substring(0, name.length + 1) === (name + '=')) {
                    cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
                    break;
                }
            }
        }
        return cookieValue;
    }

    function getCart() {
        try { return JSON.parse(localStorage.getItem(storageKey)) || []; }
        catch { return []; }
    }

    function saveCart(cart) {
        localStorage.setItem(storageKey, JSON.stringify(cart));
        updateBadge();
        if (isAuthenticatedUser) {
            syncCartToServer(cart);
        }
    }

    function money(value) {
        return `$${Number(value || 0).toFixed(2)}`;
    }

    function updateBadge() {
        const quantity = getCart().reduce((total, item) => total + (parseInt(item.cantidad, 10) || 0), 0);
        document.querySelectorAll('[data-cart-count]').forEach((badge) => { badge.textContent = quantity; });
    }

    async function syncCartToServer(cart) {
        try {
            await fetch('/carrito/sincronizar/', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-CSRFToken': getCookie('csrftoken') || '',
                },
                body: JSON.stringify({ items: cart }),
            });
        } catch {
            // Silencioso: localStorage mantiene continuidad en cliente
        }
    }

    async function hydrateAuthenticatedCart() {
        try {
            const res = await fetch('/carrito/mi-carrito/');
            if (!res.ok) return;
            const data = await res.json();
            isAuthenticatedUser = Boolean(data.authenticated);
            if (!isAuthenticatedUser) return;

            const localCart = getCart();
            if (localCart.length === 0 && Array.isArray(data.items) && data.items.length > 0) {
                const restored = data.items.map((it) => ({
                    id: String(it.producto_id),
                    nombre: it.nombre,
                    precio: Number(it.precio_unitario),
                    imagen: (it.imagen_url || '').replace(/^\/static\//, ''),
                    stock: Number(it.stock),
                    cantidad: Number(it.cantidad),
                }));
                localStorage.setItem(storageKey, JSON.stringify(restored));
                updateBadge();
                renderCart();
                renderPaymentSummary();
            } else if (localCart.length > 0) {
                syncCartToServer(localCart);
            }
        } catch {
            // Continuar con carrito local
        }
    }

    async function fetchQuote(cart) {
        if (!cart || cart.length === 0) {
            return {
                subtotal_bruto: 0,
                descuento_total: 0,
                subtotal_neto: 0,
                impuesto_nombre: 'IVA',
                impuesto_porcentaje: 0,
                impuesto_monto: 0,
                total: 0,
                lineas: [],
            };
        }
        try {
            const res = await fetch('/carrito/cotizar/', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ items: cart }),
            });
            if (res.ok) {
                lastQuote = await res.json();
                return lastQuote;
            }
        } catch {
            // Fallback local si no hay red
        }
        const subtotal = cart.reduce((acc, it) => acc + Number(it.precio) * Number(it.cantidad), 0);
        return {
            subtotal_bruto: subtotal,
            descuento_total: 0,
            subtotal_neto: subtotal,
            impuesto_nombre: 'IVA',
            impuesto_porcentaje: 0,
            impuesto_monto: 0,
            total: subtotal,
            lineas: [],
        };
    }

    function addProduct(button) {
        const stockAttr = button.dataset.stock;
        const stock = stockAttr !== undefined ? parseInt(stockAttr, 10) : 999;

        if (!isNaN(stock) && stock <= 0) {
            alert('Este producto no tiene existencias disponibles en este momento.');
            return;
        }

        let qtyToAdd = parseInt(button.dataset.cantidad || '1', 10);
        const qtyInput = document.querySelector('#cantidad-producto');
        if (qtyInput && button.dataset.usaCantidadInput === '1') {
            qtyToAdd = Math.max(1, parseInt(qtyInput.value || '1', 10));
        }
        if (isNaN(qtyToAdd) || qtyToAdd <= 0) qtyToAdd = 1;

        const product = {
            id: button.dataset.id,
            nombre: button.dataset.nombre,
            precio: Number(button.dataset.precio),
            imagen: button.dataset.imagen,
            stock: isNaN(stock) ? 999 : stock,
        };
        const cart = getCart();
        const existing = cart.find((item) => String(item.id) === String(product.id));

        if (existing) {
            const currentStock = (typeof existing.stock === 'number') ? existing.stock : product.stock;
            if (existing.cantidad + qtyToAdd > currentStock) {
                alert(`No puedes pedir más de lo que hay en existencia. Stock disponible de '${product.nombre}': ${currentStock} piezas.`);
                return;
            }
            existing.cantidad = (existing.cantidad || 1) + qtyToAdd;
            existing.stock = currentStock;
            existing.precio = product.precio;
        } else {
            if (qtyToAdd > product.stock) {
                alert(`Stock disponible de '${product.nombre}': ${product.stock} piezas.`);
                return;
            }
            cart.push({ ...product, cantidad: qtyToAdd });
        }
        saveCart(cart);

        const original = button.innerHTML;
        button.innerHTML = '<i class="bi bi-check2"></i> ¡Agregado!';
        button.classList.add('btn-success');
        button.classList.remove('btn-danger');
        setTimeout(() => {
            button.innerHTML = original;
            button.classList.remove('btn-success');
            button.classList.add('btn-danger');
        }, 1200);
    }

    async function renderCart() {
        const container = document.querySelector('#lista-carrito');
        if (!container) return;
        const cart = getCart();
        let hayExceso = false;

        container.innerHTML = cart.length ? cart.map((item) => {
            const excede = (typeof item.stock === 'number' && item.cantidad > item.stock);
            if (excede) hayExceso = true;

            return `
            <article class="card shadow-sm border-0 rounded-4 mb-3 ${excede ? 'border border-danger' : ''}">
                <div class="card-body d-flex flex-wrap align-items-center gap-3">
                    <img src="/static/${item.imagen}" alt="${item.nombre}" width="80" height="80" style="object-fit:cover" class="rounded-3" onerror="this.onerror=null; this.src='/static/img/Logo.jpeg';">
                    <div class="flex-grow-1">
                        <a href="/productos/${item.id}/" class="text-decoration-none text-dark">
                            <h2 class="h5 fw-bold mb-1">${item.nombre}</h2>
                        </a>
                        <span class="text-muted">${money(item.precio)} c/u</span>
                        ${typeof item.stock === 'number' ? `<small class="text-muted d-block">En stock: <span class="fw-bold">${item.stock} piezas</span></small>` : ''}
                        ${excede ? `<span class="badge bg-danger mt-1">Excede existencias (máximo ${item.stock})</span>` : ''}
                    </div>
                    <div class="input-group" style="width:130px">
                        <button class="btn btn-outline-secondary" type="button" data-change="-1" data-id="${item.id}">−</button>
                        <span class="form-control text-center fw-bold">${item.cantidad}</span>
                        <button class="btn btn-outline-secondary" type="button" data-change="1" data-id="${item.id}">+</button>
                    </div>
                    <strong class="fs-6 text-dark" style="min-width:85px; text-align:right;">${money(item.precio * item.cantidad)}</strong>
                    <button class="btn btn-link text-danger" type="button" aria-label="Eliminar ${item.nombre}" data-remove="${item.id}"><i class="bi bi-trash fs-5"></i></button>
                </div>
            </article>`;
        }).join('') : `
            <div class="card border-0 shadow-sm rounded-4">
                <div class="card-body text-center py-5">
                    <i class="bi bi-cart-x fs-1 text-muted"></i>
                    <p class="mt-3 mb-0 fs-5 text-muted">Tu carrito está vacío.</p>
                    <a href="/productos/" class="btn btn-danger mt-3 px-4">Explorar catálogo</a>
                </div>
            </div>`;

        const vaciarBtn = document.querySelector('#btn-vaciar-carrito');
        if (vaciarBtn) vaciarBtn.classList.toggle('d-none', cart.length === 0);

        const quote = await fetchQuote(cart);
        const subtotalElem = document.querySelector('#cart-subtotal');
        if (subtotalElem) subtotalElem.textContent = money(quote.subtotal_neto);
        const descRow = document.querySelector('#cart-descuento-row');
        const descElem = document.querySelector('#cart-descuento');
        if (descRow && descElem) {
            descRow.classList.toggle('d-none', !(quote.descuento_total > 0));
            descElem.textContent = `-${money(quote.descuento_total)}`;
        }
        const impLabel = document.querySelector('#cart-impuesto-label');
        const impElem = document.querySelector('#cart-impuesto');
        if (impLabel && impElem) {
            impLabel.textContent = `${quote.impuesto_nombre} (${Number(quote.impuesto_porcentaje || 0).toFixed(0)}%)`;
            impElem.textContent = money(quote.impuesto_monto);
        }
        const totalElem = document.querySelector('#cart-total');
        if (totalElem) totalElem.textContent = money(quote.total);

        const checkout = document.querySelector('#checkout-button');
        if (checkout) {
            checkout.classList.toggle('disabled', cart.length === 0 || hayExceso);
            if (hayExceso) {
                checkout.setAttribute('title', 'Ajusta las cantidades para no exceder las existencias disponibles.');
            } else {
                checkout.removeAttribute('title');
            }
        }
    }

    async function renderPaymentSummary() {
        const summaryContainer = document.querySelector('#resumen-pago-items');
        if (!summaryContainer) return;
        const cart = getCart();
        if (cart.length === 0) {
            summaryContainer.innerHTML = '<div class="alert alert-warning mb-0">No hay productos en el carrito. <a href="/productos/">Ver catálogo</a></div>';
            const btn = document.querySelector('#btn-confirmar-pago');
            if (btn) btn.disabled = true;
            return;
        }

        const quote = await fetchQuote(cart);
        const lineas = quote.lineas && quote.lineas.length ? quote.lineas : cart.map((it) => ({
            nombre: it.nombre,
            cantidad: it.cantidad,
            precio_final: it.precio,
            subtotal_neto: it.precio * it.cantidad,
            promocion: null,
        }));

        let html = '<ul class="list-group list-group-flush mb-3">';
        lineas.forEach((item) => {
            html += `
                <li class="list-group-item d-flex justify-content-between align-items-center px-0 bg-transparent">
                    <div>
                        <div class="fw-semibold">${item.nombre}</div>
                        <small class="text-muted">${item.cantidad} × ${money(item.precio_final)}
                            ${item.promocion ? `<span class="badge bg-success-subtle text-success ms-1">${item.promocion}</span>` : ''}
                        </small>
                    </div>
                    <span class="fw-bold">${money(item.subtotal_neto)}</span>
                </li>
            `;
        });
        html += '</ul>';
        html += `
            <div class="border-top pt-2 small">
                <div class="d-flex justify-content-between mb-1"><span class="text-muted">Subtotal:</span><span>${money(quote.subtotal_neto)}</span></div>
                ${quote.descuento_total > 0 ? `<div class="d-flex justify-content-between mb-1 text-success"><span>Descuento promociones:</span><span>-${money(quote.descuento_total)}</span></div>` : ''}
                <div class="d-flex justify-content-between mb-2"><span class="text-muted">Impuestos (${quote.impuesto_nombre} ${Number(quote.impuesto_porcentaje || 0).toFixed(0)}%):</span><span>${money(quote.impuesto_monto)}</span></div>
            </div>
            <div class="d-flex justify-content-between fs-5 fw-bold border-top pt-2">
                <span>Total:</span><span class="text-danger" id="checkout-total-monto" data-total="${quote.total}">${money(quote.total)}</span>
            </div>
        `;
        summaryContainer.innerHTML = html;
    }

    function setupProductDetailQty() {
        const input = document.querySelector('#cantidad-producto');
        if (!input) return;
        const maxStock = parseInt(input.getAttribute('max') || '999', 10);
        document.querySelector('#qty-minus')?.addEventListener('click', () => {
            const val = Math.max(1, (parseInt(input.value, 10) || 1) - 1);
            input.value = val;
        });
        document.querySelector('#qty-plus')?.addEventListener('click', () => {
            const val = Math.min(maxStock, (parseInt(input.value, 10) || 1) + 1);
            input.value = val;
        });
    }

    document.addEventListener('click', (event) => {
        const add = event.target.closest('[data-agregar-carrito]');
        if (add) addProduct(add);

        const change = event.target.closest('[data-change]');
        if (change) {
            const cart = getCart();
            const item = cart.find((entry) => String(entry.id) === String(change.dataset.id));
            if (item) {
                const delta = Number(change.dataset.change);
                if (delta > 0 && typeof item.stock === 'number' && item.cantidad + delta > item.stock) {
                    alert(`No es posible pedir más de lo que hay en existencia. Solo hay ${item.stock} piezas de '${item.nombre}'.`);
                    return;
                }
                item.cantidad += delta;
                saveCart(cart.filter((entry) => entry.cantidad > 0));
                renderCart();
            }
        }

        const remove = event.target.closest('[data-remove]');
        if (remove) {
            saveCart(getCart().filter((entry) => String(entry.id) !== String(remove.dataset.remove)));
            renderCart();
        }

        const vaciar = event.target.closest('#btn-vaciar-carrito');
        if (vaciar) {
            saveCart([]);
            renderCart();
        }
    });

    function setupPaymentForm() {
        const paymentForm = document.querySelector('#payment-form');
        if (!paymentForm) return;

        const radios = paymentForm.querySelectorAll('input[name="metodo_pago"]');
        const seccionTarjeta = document.querySelector('#panel-tarjeta');
        const seccionPaypal = document.querySelector('#panel-paypal');
        const seccionTransferencia = document.querySelector('#panel-transferencia');
        const seccionMonedero = document.querySelector('#panel-monedero-info');
        const submitBtn = document.querySelector('#btn-confirmar-pago');

        const monederoModalEl = document.querySelector('#modalPagoMonedero');
        const monederoModal = monederoModalEl && window.bootstrap ? new window.bootstrap.Modal(monederoModalEl) : null;

        function toggleMetodoUI() {
            const metodo = paymentForm.querySelector('input[name="metodo_pago"]:checked')?.value || 'TARJETA';
            seccionTarjeta?.classList.toggle('d-none', metodo !== 'TARJETA');
            seccionPaypal?.classList.toggle('d-none', metodo !== 'PAYPAL');
            seccionTransferencia?.classList.toggle('d-none', metodo !== 'TRANSFERENCIA');
            seccionMonedero?.classList.toggle('d-none', metodo !== 'MONEDERO');

            if (seccionTarjeta) {
                seccionTarjeta.querySelectorAll('input').forEach((inp) => {
                    inp.required = (metodo === 'TARJETA');
                });
            }

            if (submitBtn) {
                submitBtn.innerHTML = metodo === 'MONEDERO'
                    ? '<i class="bi bi-wallet2 me-2"></i> Pagar con Monedero'
                    : '<i class="bi bi-lock-fill me-2"></i> Confirmar y Pagar';
            }
        }

        radios.forEach((r) => r.addEventListener('change', toggleMetodoUI));
        toggleMetodoUI();

        document.querySelector('#select-direccion-guardada')?.addEventListener('change', (e) => {
            if (e.target.value) {
                const dirInput = document.querySelector('#direccion');
                if (dirInput) dirInput.value = e.target.value;
            }
        });

        async function ejecutarPago() {
            const cart = getCart();
            const resultBox = document.querySelector('#payment-result');
            if (!cart || cart.length === 0) {
                if (resultBox) {
                    resultBox.className = 'alert alert-danger mt-4';
                    resultBox.textContent = 'El carrito está vacío. Agrega productos antes de confirmar el pago.';
                    resultBox.classList.remove('d-none');
                }
                return;
            }

            const metodo = paymentForm.querySelector('input[name="metodo_pago"]:checked')?.value || 'TARJETA';
            const nombre = document.querySelector('#nombre')?.value?.trim() || '';
            const email = document.querySelector('#email')?.value?.trim() || '';
            const telefono = document.querySelector('#telefono')?.value?.trim() || '';
            const direccion = document.querySelector('#direccion')?.value?.trim() || '';

            if (submitBtn) {
                submitBtn.disabled = true;
                submitBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-2" role="status"></span> Procesando...';
            }
            const btnMonederoConfirm = document.querySelector('#btn-confirmar-monedero');
            if (btnMonederoConfirm) btnMonederoConfirm.disabled = true;

            const csrfToken = getCookie('csrftoken') || document.querySelector('input[name="csrfmiddlewaretoken"]')?.value || '';

            try {
                const response = await fetch('/pago/', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                        'X-CSRFToken': csrfToken,
                    },
                    body: JSON.stringify({
                        nombre,
                        email,
                        telefono,
                        direccion,
                        metodo_pago: metodo,
                        items: cart,
                    }),
                });

                const data = await response.json();
                if (monederoModal) monederoModal.hide();

                if (data.success) {
                    localStorage.removeItem(storageKey);
                    updateBadge();

                    document.querySelector('#checkout-grid')?.classList.add('d-none');
                    document.querySelector('#demo-alert')?.classList.add('d-none');

                    if (resultBox) {
                        resultBox.className = 'card border-0 shadow-lg text-center p-4 p-md-5 bg-white rounded-4';
                        resultBox.innerHTML = `
                            <div class="mb-3">
                                <div class="bg-success text-white rounded-circle d-inline-flex align-items-center justify-content-center" style="width: 76px; height: 76px;">
                                    <i class="bi bi-check-lg fs-1"></i>
                                </div>
                            </div>
                            <h2 class="h3 fw-bold text-success mb-2">¡Compra realizada con éxito!</h2>
                            <p class="text-muted">Tu orden fue registrada e integrada con CRM, SCM y ERP.</p>
                            <div class="bg-light p-4 rounded-4 my-3 text-start mx-auto" style="max-width: 480px;">
                                <div class="d-flex justify-content-between mb-2">
                                    <span class="text-muted">Orden:</span>
                                    <strong class="text-dark">${data.folio}</strong>
                                </div>
                                <div class="d-flex justify-content-between mb-2">
                                    <span class="text-muted">Pago:</span>
                                    <strong class="text-dark">${data.metodo_pago_display}</strong>
                                </div>
                                ${data.metodo_pago === 'MONEDERO' ? `
                                <div class="d-flex justify-content-between mb-2">
                                    <span class="text-muted">Saldo actual en Monedero:</span>
                                    <strong class="text-success">${money(data.saldo_monedero)}</strong>
                                </div>` : ''}
                                <hr class="my-2">
                                <div class="d-flex justify-content-between small mb-1">
                                    <span class="text-muted">Subtotal:</span>
                                    <span>${money(data.subtotal - (data.descuento || 0))}</span>
                                </div>
                                ${data.descuento > 0 ? `
                                <div class="d-flex justify-content-between small text-success mb-1">
                                    <span>Descuento:</span>
                                    <span>-${money(data.descuento)}</span>
                                </div>` : ''}
                                <div class="d-flex justify-content-between small mb-2">
                                    <span class="text-muted">${data.impuesto_nombre} (${Number(data.impuesto_porcentaje).toFixed(0)}%):</span>
                                    <span>${money(data.impuesto_monto)}</span>
                                </div>
                                <div class="d-flex justify-content-between fs-5 fw-bold">
                                    <span>Total pagado:</span>
                                    <strong class="text-danger">${money(data.total)}</strong>
                                </div>
                            </div>
                            <p class="small text-muted mb-4">
                                <i class="bi bi-envelope-check me-1"></i>
                                Hemos enviado el detalle de tu compra al correo: <strong>${data.correo}</strong>
                            </p>
                            <div class="d-flex flex-column flex-sm-row justify-content-center gap-2">
                                ${isAuthenticatedUser ? `<a href="/mis-pedidos/${data.pedido_id}/" class="btn btn-outline-dark px-4 py-2"><i class="bi bi-receipt me-1"></i> Ver mi pedido</a>` : ''}
                                <a href="/productos/" class="btn btn-danger px-4 py-2"><i class="bi bi-shop me-1"></i> Seguir comprando</a>
                            </div>
                        `;
                        resultBox.classList.remove('d-none');
                    }
                } else {
                    if (resultBox) {
                        resultBox.className = 'alert alert-danger mt-4';
                        resultBox.textContent = data.error || 'Ocurrió un error al procesar el pedido.';
                        resultBox.classList.remove('d-none');
                    }
                    if (submitBtn) {
                        submitBtn.disabled = false;
                        toggleMetodoUI();
                    }
                    if (btnMonederoConfirm) btnMonederoConfirm.disabled = false;
                }
            } catch {
                if (monederoModal) monederoModal.hide();
                if (resultBox) {
                    resultBox.className = 'alert alert-danger mt-4';
                    resultBox.textContent = 'Error de conexión con el servidor. Inténtalo de nuevo.';
                    resultBox.classList.remove('d-none');
                }
                if (submitBtn) {
                    submitBtn.disabled = false;
                    toggleMetodoUI();
                }
                if (btnMonederoConfirm) btnMonederoConfirm.disabled = false;
            }
        }

        paymentForm.addEventListener('submit', async (event) => {
            event.preventDefault();
            const metodo = paymentForm.querySelector('input[name="metodo_pago"]:checked')?.value || 'TARJETA';
            if (metodo === 'MONEDERO' && monederoModal) {
                const saldoDisp = Number(paymentForm.dataset.saldoMonedero || 0);
                const totalPagar = Number(document.querySelector('#checkout-total-monto')?.dataset?.total || (lastQuote ? lastQuote.total : 0));
                const despues = saldoDisp - totalPagar;

                document.querySelector('#monedero-modal-saldo').textContent = money(saldoDisp);
                document.querySelector('#monedero-modal-total').textContent = money(totalPagar);
                const despuesEl = document.querySelector('#monedero-modal-despues');
                const alertaInsuf = document.querySelector('#monedero-modal-alerta');
                const btnConfirm = document.querySelector('#btn-confirmar-monedero');

                if (despues < 0) {
                    despuesEl.textContent = money(despues);
                    despuesEl.className = 'fw-bold text-danger';
                    alertaInsuf.classList.remove('d-none');
                    if (btnConfirm) btnConfirm.disabled = true;
                } else {
                    despuesEl.textContent = money(despues);
                    despuesEl.className = 'fw-bold text-success';
                    alertaInsuf.classList.add('d-none');
                    if (btnConfirm) btnConfirm.disabled = false;
                }
                monederoModal.show();
                return;
            }
            await ejecutarPago();
        });

        document.querySelector('#btn-confirmar-monedero')?.addEventListener('click', ejecutarPago);
    }

    updateBadge();
    setupProductDetailQty();
    renderCart();
    renderPaymentSummary();
    setupPaymentForm();
    hydrateAuthenticatedCart();
}());
