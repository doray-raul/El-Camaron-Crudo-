(function () {
    const storageKey = 'elCamaronCrudoCart';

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
    }

    function money(value) {
        return `$${Number(value).toFixed(2)}`;
    }

    function updateBadge() {
        const quantity = getCart().reduce((total, item) => total + (parseInt(item.cantidad) || 0), 0);
        document.querySelectorAll('[data-cart-count]').forEach((badge) => { badge.textContent = quantity; });
    }

    function addProduct(button) {
        const stockAttr = button.dataset.stock;
        const stock = stockAttr !== undefined ? parseInt(stockAttr) : 999;

        if (!isNaN(stock) && stock <= 0) {
            alert('Este producto no tiene existencias disponibles en este momento.');
            return;
        }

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
            if (existing.cantidad >= currentStock) {
                alert(`No puedes pedir más de lo que hay en existencia. Stock disponible de '${product.nombre}': ${currentStock} piezas.`);
                return;
            }
            existing.cantidad = (existing.cantidad || 1) + 1;
            existing.stock = currentStock;
        } else {
            cart.push({ ...product, cantidad: 1 });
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

    function renderCart() {
        const container = document.querySelector('#lista-carrito');
        if (!container) return;
        const cart = getCart();
        const subtotal = cart.reduce((total, item) => total + item.precio * item.cantidad, 0);
        let hayExceso = false;

        container.innerHTML = cart.length ? cart.map((item) => {
            const excede = (typeof item.stock === 'number' && item.cantidad > item.stock);
            if (excede) hayExceso = true;

            return `
            <article class="card shadow-sm border-0 mb-3 ${excede ? 'border-danger' : ''}"><div class="card-body d-flex align-items-center gap-3">
                <img src="/static/${item.imagen}" alt="${item.nombre}" width="80" height="80" style="object-fit:cover" class="rounded" onerror="this.onerror=null; this.src='/static/img/Logo.jpeg';">
                <div class="flex-grow-1">
                    <h2 class="h5 mb-1">${item.nombre}</h2>
                    <span class="text-muted">${money(item.precio)} c/u</span>
                    ${typeof item.stock === 'number' ? `<small class="text-muted d-block">Disponibles: <span class="fw-bold">${item.stock}</span></small>` : ''}
                    ${excede ? `<span class="badge bg-danger mt-1">Excede existencias (máximo ${item.stock})</span>` : ''}
                </div>
                <div class="input-group" style="width:120px">
                    <button class="btn btn-outline-secondary" data-change="-1" data-id="${item.id}">−</button>
                    <span class="form-control text-center">${item.cantidad}</span>
                    <button class="btn btn-outline-secondary" data-change="1" data-id="${item.id}">+</button>
                </div>
                <strong>${money(item.precio * item.cantidad)}</strong>
                <button class="btn btn-link text-danger" aria-label="Eliminar ${item.nombre}" data-remove="${item.id}"><i class="bi bi-trash"></i></button>
            </div></article>`;
        }).join('') : '<div class="card border-0 shadow-sm"><div class="card-body text-center py-5"><i class="bi bi-cart-x fs-1 text-muted"></i><p class="mt-3 mb-0">Tu carrito está vacío.</p><a href="/productos/" class="btn btn-danger btn-sm mt-3">Ver productos</a></div></div>';
        
        const subtotalElem = document.querySelector('#cart-subtotal');
        if (subtotalElem) subtotalElem.textContent = money(subtotal);
        const totalElem = document.querySelector('#cart-total');
        if (totalElem) totalElem.textContent = money(subtotal);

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

    function renderPaymentSummary() {
        const summaryContainer = document.querySelector('#resumen-pago-items');
        if (!summaryContainer) return;
        const cart = getCart();
        if (cart.length === 0) {
            summaryContainer.innerHTML = '<div class="alert alert-warning mb-0">No hay productos en el carrito. <a href="/productos/">Ver catálogo</a></div>';
            const btn = document.querySelector('#btn-confirmar-pago');
            if (btn) btn.disabled = true;
            return;
        }

        let total = 0;
        let html = '<ul class="list-group list-group-flush mb-3">';
        cart.forEach(item => {
            const itemTotal = item.precio * item.cantidad;
            total += itemTotal;
            html += `
                <li class="list-group-item d-flex justify-content-between align-items-center px-0 bg-transparent">
                    <div>
                        <div class="fw-semibold">${item.nombre}</div>
                        <small class="text-muted">${item.cantidad} × ${money(item.precio)}</small>
                    </div>
                    <span class="fw-bold">${money(itemTotal)}</span>
                </li>
            `;
        });
        html += '</ul>';
        html += `<div class="d-flex justify-content-between fs-5 fw-bold border-top pt-2"><span>Total a pagar:</span><span class="text-danger">${money(total)}</span></div>`;
        summaryContainer.innerHTML = html;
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
    });

    const paymentForm = document.querySelector('#payment-form');
    if (paymentForm) {
        paymentForm.addEventListener('submit', async (event) => {
            event.preventDefault();
            const cart = getCart();
            const resultBox = document.querySelector('#payment-result');
            const submitBtn = document.querySelector('#btn-confirmar-pago');

            if (!cart || cart.length === 0) {
                if (resultBox) {
                    resultBox.className = 'alert alert-danger mt-4';
                    resultBox.textContent = 'El carrito está vacío. Agrega productos antes de confirmar el pago.';
                    resultBox.classList.remove('d-none');
                }
                return;
            }

            const nombre = document.querySelector('#nombre')?.value?.trim() || '';
            const email = document.querySelector('#email')?.value?.trim() || '';
            const telefono = document.querySelector('#telefono')?.value?.trim() || '';
            const direccion = document.querySelector('#direccion')?.value?.trim() || '';

            if (submitBtn) {
                submitBtn.disabled = true;
                submitBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-2" role="status" aria-hidden="true"></span> Procesando pedido...';
            }

            const csrfToken = getCookie('csrftoken') || document.querySelector('input[name="csrfmiddlewaretoken"]')?.value || '';

            try {
                const response = await fetch('/pago/', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                        'X-CSRFToken': csrfToken
                    },
                    body: JSON.stringify({
                        nombre: nombre,
                        email: email,
                        telefono: telefono,
                        direccion: direccion,
                        items: cart
                    })
                });

                const data = await response.json();

                if (data.success) {
                    localStorage.removeItem(storageKey);
                    updateBadge();

                    // Ocultar formulario y mostrar comprobante de compra exitosa
                    paymentForm.classList.add('d-none');
                    const demoAlert = document.querySelector('#demo-alert');
                    if (demoAlert) demoAlert.classList.add('d-none');
                    const summaryCard = document.querySelector('#resumen-pago-card');
                    if (summaryCard) summaryCard.classList.add('d-none');

                    if (resultBox) {
                        resultBox.className = 'card border-0 shadow-lg text-center p-4 p-md-5 bg-white rounded-4';
                        resultBox.innerHTML = `
                            <div class="mb-4">
                                <div class="bg-success text-white rounded-circle d-inline-flex align-items-center justify-content-center" style="width: 72px; height: 72px;">
                                    <i class="bi bi-check-lg fs-1"></i>
                                </div>
                            </div>
                            <h2 class="h3 fw-bold text-success mb-2">¡Pago Confirmado!</h2>
                            <p class="text-muted">Tu pedido ha sido registrado con éxito y ya está en preparación.</p>
                            <div class="bg-light p-3 rounded-3 my-3 text-start">
                                <div class="d-flex justify-content-between mb-1">
                                    <span class="text-muted">Folio de Pedido:</span>
                                    <strong class="text-dark">#${data.pedido_id}</strong>
                                </div>
                                <div class="d-flex justify-content-between mb-1">
                                    <span class="text-muted">Cliente:</span>
                                    <strong class="text-dark">${data.cliente}</strong>
                                </div>
                                <div class="d-flex justify-content-between mb-1">
                                    <span class="text-muted">Total Pagado:</span>
                                    <strong class="text-danger fs-5">$${Number(data.total).toFixed(2)}</strong>
                                </div>
                                <div class="d-flex justify-content-between">
                                    <span class="text-muted">Estado:</span>
                                    <span class="badge bg-success">PAGADO</span>
                                </div>
                            </div>
                            <p class="small text-muted mb-4"><i class="bi bi-info-circle me-1"></i> Hemos enviado la confirmación y detalles de entrega a <strong>${email}</strong>.</p>
                            <div class="d-flex flex-column flex-sm-row justify-content-center gap-2">
                                <a href="/productos/" class="btn btn-danger px-4 py-2"><i class="bi bi-shop me-1"></i> Seguir Comprando</a>
                                <a href="/" class="btn btn-outline-secondary px-4 py-2"><i class="bi bi-house me-1"></i> Volver al Inicio</a>
                            </div>
                        `;
                        resultBox.classList.remove('d-none');
                    }
                } else {
                    if (resultBox) {
                        resultBox.className = 'alert alert-danger mt-4';
                        resultBox.textContent = data.error || 'Ocurrió un error al procesar el pedido. Por favor intenta de nuevo.';
                        resultBox.classList.remove('d-none');
                    }
                    if (submitBtn) {
                        submitBtn.disabled = false;
                        submitBtn.innerHTML = '<i class="bi bi-lock-fill"></i> Confirmar pedido';
                    }
                }
            } catch (err) {
                if (resultBox) {
                    resultBox.className = 'alert alert-danger mt-4';
                    resultBox.textContent = 'Error de conexión con el servidor. Verifica tu conexión e inténtalo nuevamente.';
                    resultBox.classList.remove('d-none');
                }
                if (submitBtn) {
                    submitBtn.disabled = false;
                    submitBtn.innerHTML = '<i class="bi bi-lock-fill"></i> Confirmar pedido';
                }
            }
        });
    }

    updateBadge();
    renderCart();
    renderPaymentSummary();
}());
