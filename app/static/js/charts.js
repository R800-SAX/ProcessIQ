/* Shared ProcessIQ chart utilities: PNG & formula-safe CSV export */

window.ProcessIQCharts = {
  escapeCsvCell(val) {
    if (val === null || val === undefined) return "";
    let s = String(val);
    if (/^[=+\-@\t\r]/.test(s)) {
      s = "'" + s;
    }
    if (/[",\n\r]/.test(s)) {
      s = '"' + s.replace(/"/g, '""') + '"';
    }
    return s;
  },

  exportChartPNG(chartInstance, filename) {
    if (!chartInstance) return;
    const link = document.createElement("a");
    link.href = chartInstance.toBase64Image("image/png", 1.0);
    link.download = filename || "processiq_chart.png";
    link.click();
  },

  exportCSV(headers, rows, filename) {
    const lines = [
      headers.map((h) => this.escapeCsvCell(h)).join(","),
      ...rows.map((r) => r.map((c) => this.escapeCsvCell(c)).join(","))
    ];
    const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename || "processiq_export.csv";
    link.click();
    URL.revokeObjectURL(url);
  }
};
