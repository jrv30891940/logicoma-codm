// Configuración de la web. Solo cambia esto si cambia tu URL de R2.
const CONFIG = {
  // URL pública de tu bucket (sin "/" al final)
  R2_URL: "https://pub-500f86ca40d6490bbd5e582a6097ce46.r2.dev",
  NOMBRE: "Logicoma CODM",
  // Cuántas noticias se muestran cada vez
  POR_PAGINA: 20,

  // Cuenta regresiva de temporada / evento principal (edita fecha en formato ISO con zona horaria)
  TEMPORADA: {
    activa: true,
    etiqueta: "Próxima temporada",
    titulo: "Temporada 1 • 2027",
    fechaFin: "2027-01-15T00:00:00Z",
    nota: "Pase de batalla y rotación de modos",
  },

  // Códigos de canje de Call of Duty: Mobile
  URL_CANJE: "https://www.callofduty.com/redemption",
  CODIGOS_CANJE: [
    // Ejemplo:
    // { codigo: "CODM2026GIFT", recompensa: "Recompensa de temporada", activo: true, expira: "2027-01-31" },
  ],
};
