/* Visualizador de comprovantes em tela cheia (imagem com zoom e PDF). */
(function () {
    'use strict';

    const MIN_SCALE = 0.5;
    const MAX_SCALE = 4;
    const ZOOM_STEP = 0.25;

    function setContentClass(container, className) {
        container.className = className;
        container.style.cssText = '';
    }

    function showLoading(container, message) {
        setContentClass(container, 'proof-modal-content');
        container.innerHTML = '';
        const status = document.createElement('div');
        status.className = 'proof-status';
        status.innerHTML = `
            <div class="spinner-border text-primary" role="status">
                <span class="visually-hidden">Carregando...</span>
            </div>
        `;
        const text = document.createElement('p');
        text.className = 'mt-2 mb-0';
        text.textContent = message || 'Carregando comprovante...';
        status.appendChild(text);
        container.appendChild(status);
    }

    function showError(container, message) {
        setContentClass(container, 'proof-modal-content');
        container.innerHTML = '';
        const status = document.createElement('div');
        status.className = 'proof-status';
        status.innerHTML = `
            <i class="bi bi-exclamation-triangle text-danger"></i>
        `;
        const title = document.createElement('p');
        title.className = 'mt-3 mb-1 text-danger';
        title.textContent = message;
        const detail = document.createElement('p');
        detail.className = 'text-muted mb-0';
        detail.innerHTML = '<small>Verifique se o arquivo ainda existe ou tente novamente</small>';
        status.appendChild(title);
        status.appendChild(detail);
        container.appendChild(status);
    }

    function showUnsupported(container) {
        setContentClass(container, 'proof-modal-content');
        container.innerHTML = '';
        const status = document.createElement('div');
        status.className = 'proof-status';
        status.innerHTML = `
            <i class="bi bi-file-earmark-text"></i>
            <p class="mt-3 mb-1">Visualização não disponível para este tipo de arquivo</p>
            <p class="text-muted mb-0"><small>Use o botão de download para abrir o arquivo</small></p>
        `;
        container.appendChild(status);
    }

    function showPdf(container, url) {
        setContentClass(container, 'proof-modal-content');
        container.innerHTML = '';
        const iframe = document.createElement('iframe');
        iframe.src = url;
        iframe.className = 'proof-viewer-iframe';
        iframe.title = 'Comprovante PDF';
        container.appendChild(iframe);
    }

    function showImage(container, url, options) {
        options = options || {};
        setContentClass(container, 'proof-modal-content');
        container.innerHTML = '';

        const viewer = document.createElement('div');
        viewer.className = 'proof-viewer';

        const toolbar = document.createElement('div');
        toolbar.className = 'proof-viewer-toolbar';
        toolbar.innerHTML = `
            <button type="button" class="btn btn-outline-secondary btn-sm proof-zoom-out"
                    title="Diminuir zoom (Ctrl + roda do mouse)" aria-label="Diminuir zoom">
                <i class="bi bi-zoom-out"></i>
            </button>
            <span class="proof-viewer-zoom-label" aria-live="polite">100%</span>
            <button type="button" class="btn btn-outline-secondary btn-sm proof-zoom-in"
                    title="Aumentar zoom (Ctrl + roda do mouse)" aria-label="Aumentar zoom">
                <i class="bi bi-zoom-in"></i>
            </button>
            <button type="button" class="btn btn-outline-secondary btn-sm proof-zoom-reset"
                    title="Ajustar à tela" aria-label="Ajustar à tela">
                <i class="bi bi-arrows-angle-contract"></i>
            </button>
            <span class="proof-viewer-dimensions"></span>
        `;

        const zoomOutBtn = toolbar.querySelector('.proof-zoom-out');
        const zoomInBtn = toolbar.querySelector('.proof-zoom-in');
        const resetBtn = toolbar.querySelector('.proof-zoom-reset');
        const zoomLabel = toolbar.querySelector('.proof-viewer-zoom-label');
        const dimensions = toolbar.querySelector('.proof-viewer-dimensions');

        const stage = document.createElement('div');
        stage.className = 'proof-viewer-stage';
        stage.tabIndex = 0;

        const img = document.createElement('img');
        img.className = 'proof-viewer-img';
        img.alt = options.alt || 'Comprovante';
        img.draggable = false;

        stage.appendChild(img);
        viewer.appendChild(toolbar);
        viewer.appendChild(stage);
        container.appendChild(viewer);

        let scale = 1;
        let translateX = 0;
        let translateY = 0;

        function applyTransform() {
            img.style.transform = `translate(${translateX}px, ${translateY}px) scale(${scale})`;
            zoomLabel.textContent = Math.round(scale * 100) + '%';
            zoomOutBtn.disabled = scale <= MIN_SCALE;
            zoomInBtn.disabled = scale >= MAX_SCALE;
            stage.classList.toggle('is-zoomed', scale > 1);
        }

        function setScale(nextScale) {
            const clamped = Math.min(MAX_SCALE, Math.max(MIN_SCALE, nextScale));
            scale = Math.round(clamped * 100) / 100;
            if (scale <= 1) {
                translateX = 0;
                translateY = 0;
            }
            applyTransform();
        }

        function resetZoom() {
            scale = 1;
            translateX = 0;
            translateY = 0;
            applyTransform();
        }

        zoomOutBtn.addEventListener('click', () => setScale(scale - ZOOM_STEP));
        zoomInBtn.addEventListener('click', () => setScale(scale + ZOOM_STEP));
        resetBtn.addEventListener('click', resetZoom);

        stage.addEventListener('dblclick', () => {
            if (scale > 1) {
                resetZoom();
            } else {
                setScale(2);
            }
        });

        stage.addEventListener('wheel', (event) => {
            if (!event.ctrlKey && !event.metaKey) return;
            event.preventDefault();
            setScale(scale + (event.deltaY < 0 ? ZOOM_STEP : -ZOOM_STEP));
        }, { passive: false });

        stage.addEventListener('keydown', (event) => {
            if (event.key === '+' || event.key === '=') {
                event.preventDefault();
                setScale(scale + ZOOM_STEP);
            } else if (event.key === '-') {
                event.preventDefault();
                setScale(scale - ZOOM_STEP);
            } else if (event.key === '0') {
                event.preventDefault();
                resetZoom();
            }
        });

        let dragging = false;
        let dragStartX = 0;
        let dragStartY = 0;

        stage.addEventListener('pointerdown', (event) => {
            if (scale <= 1) return;
            dragging = true;
            dragStartX = event.clientX - translateX;
            dragStartY = event.clientY - translateY;
            stage.classList.add('is-dragging');
            if (stage.setPointerCapture) stage.setPointerCapture(event.pointerId);
        });

        stage.addEventListener('pointermove', (event) => {
            if (!dragging) return;
            translateX = event.clientX - dragStartX;
            translateY = event.clientY - dragStartY;
            applyTransform();
        });

        function stopDrag(event) {
            if (!dragging) return;
            dragging = false;
            stage.classList.remove('is-dragging');
            if (stage.releasePointerCapture && stage.hasPointerCapture &&
                    stage.hasPointerCapture(event.pointerId)) {
                stage.releasePointerCapture(event.pointerId);
            }
        }

        stage.addEventListener('pointerup', stopDrag);
        stage.addEventListener('pointercancel', stopDrag);

        img.addEventListener('load', () => {
            if (img.naturalWidth && img.naturalHeight) {
                dimensions.textContent = `${img.naturalWidth} × ${img.naturalHeight} px`;
            }
            applyTransform();
        });

        img.addEventListener('error', () => {
            showError(container, 'Erro ao carregar a imagem');
        });

        img.src = url;
        applyTransform();
    }

    window.ProofViewer = {
        showLoading: showLoading,
        showImage: showImage,
        showPdf: showPdf,
        showError: showError,
        showUnsupported: showUnsupported,
    };
})();
