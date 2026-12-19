/* AI assistance (Gemini) was used for structuring and debugging this file. */
document.addEventListener("DOMContentLoaded", async () => {
    const canvas = document.getElementById("categoryChart");
    if (!canvas) {
        return;
    }

    const groupId = canvas.dataset.groupId;
    try {
        const response = await fetch(`/api/group/${groupId}/summary`);
        if (!response.ok) {
            return;
        }
        const data = await response.json();
        if (!data.labels || data.labels.length === 0) {
            return;
        }

        new Chart(canvas, {
            type: "doughnut",
            data: {
                labels: data.labels,
                datasets: [{
                    data: data.totals,
                    backgroundColor: [
                        "#0d6efd",
                        "#198754",
                        "#ffc107",
                        "#dc3545",
                        "#6f42c1",
                        "#6c757d"
                    ],
                    borderWidth: 2
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: {
                        position: "right"
                    },
                    tooltip: {
                        callbacks: {
                            label: (context) => {
                                const value = Number(context.raw || 0).toFixed(2);
                                return ` ${context.label}: ${value}`;
                            }
                        }
                    }
                }
            }
        });
    } catch (err) {
        console.error("Failed to load category chart:", err);
    }
});