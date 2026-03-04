let chartInstance = null;

async function loadData() {
  try {
    const res = await fetch('/api/assets');
    const assets = await res.json();

    // Карточки
    const cardsContainer = document.getElementById('cards');
    cardsContainer.innerHTML = '';
    assets.forEach(a => {
      const ch = a.change_24h || 0;
      const cls = ch >= 0 ? 'positive change' : 'negative change';
      const sign = ch >= 0 ? '+' : '';

      const html = `
        <div class="col-6 col-md-4 col-lg-3 mb-3">
          <div class="card h-100 text-center p-3 clickable" data-id="${a.id}" data-name="${a.name} (${a.symbol})">
            <h5>${a.symbol}</h5>
            <div class="coin-name">${a.name}</div>
            <h4>${a.last_price ? a.last_price.toLocaleString('ru-RU') : '—'} ₽</h4>
            <div class="${cls} fs-5 mb-2">${sign}${ch ? ch.toFixed(2) + '%' : '—'}</div>
            <div class="update-time">
              ${a.last_updated ? new Date(a.last_updated).toLocaleString('ru-RU', {dateStyle: 'short', timeStyle: 'short'}) : '—'}
            </div>
          </div>
        </div>`;
      cardsContainer.innerHTML += html;
    });

    // Таблица
    const tbody = document.querySelector('#assetsTable tbody');
    if (tbody) {
      tbody.innerHTML = '';
      assets.forEach(a => {
        const ch = a.change_24h || 0;
        const cls = ch >= 0 ? 'positive' : 'negative';
        const sign = ch >= 0 ? '+' : '';
        const row = `
          <tr class="clickable" data-id="${a.id}" data-name="${a.name} (${a.symbol})">
            <td><strong>${a.symbol}</strong><br><small>${a.name}</small></td>
            <td>${a.last_price ? a.last_price.toLocaleString('ru-RU') : '—'}</td>
            <td class="${cls}">${sign}${ch ? ch.toFixed(2) + '%' : '—'}%</td>
            <td>${a.last_updated ? new Date(a.last_updated).toLocaleString('ru-RU') : '—'}</td>
          </tr>`;
        tbody.innerHTML += row;
      });
    }
  } catch (err) {
    console.error("Ошибка загрузки:", err);
  }
}

async function renderChart(assetId) {
  try {
    const res = await fetch(`/api/history/${assetId}?period=1h`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);

    const data = await res.json();

    const labels = data.map(d => {
      const date = new Date(d.timestamp);
      return date.toLocaleTimeString('ru-RU', {hour:'2-digit', minute:'2-digit'});
    });

    const prices = data.map(d => d.price_rub);

    const ctx = document.getElementById('priceChart').getContext('2d');
    if (chartInstance) chartInstance.destroy();

    chartInstance = new Chart(ctx, {
      type: 'line',
      data: {
        labels,
        datasets: [{
          label: '₽',
          data: prices,
          borderColor: '#58a6ff',
          backgroundColor: 'rgba(88,166,255,0.15)',
          tension: 0.3,
          fill: true,
          pointRadius: 4,
          pointHoverRadius: 8,
          borderWidth: 2.5,
        }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: {
          y: { grid: { color: '#30363d' }, ticks: { color: '#adbac7' } },
          x: { grid: { display: false }, ticks: { color: '#adbac7' } }
        },
        plugins: {
          legend: { display: false },
          tooltip: {
            callbacks: {
              label: ctx => `${ctx.parsed.y.toLocaleString('ru-RU')} ₽`,
              title: ctx => new Date(data[ctx[0].dataIndex].timestamp)
                .toLocaleString('ru-RU', {dateStyle: 'medium', timeStyle: 'short'})
            }
          }
        }
      }
    });
  } catch (err) {
    console.error("Ошибка графика:", err);
  }
}

function showChart(assetId, title) {
  document.getElementById('modalTitle').textContent = title;

  const modalEl = document.getElementById('chartModal');
  const modal = new bootstrap.Modal(modalEl);

  renderChart(assetId);
  modal.show();

  modalEl.addEventListener('hidden.bs.modal', () => {
    if (chartInstance) {
      chartInstance.destroy();
      chartInstance = null;
    }
  }, { once: true });
}

document.addEventListener('click', e => {
  const clickable = e.target.closest('.clickable');
  if (clickable) {
    const id = clickable.dataset.id;
    const name = clickable.dataset.name;
    showChart(id, name);
  }
});

loadData();
setInterval(loadData, 60000);