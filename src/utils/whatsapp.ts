const WHATSAPP_FALLBACK_URL =
  'https://wa.me/212700979284?text=' +
  encodeURIComponent('مرحباً، لدي استفسار بخصوص تطبيق لمحة.');

export async function openWhatsAppContact(): Promise<void> {
  if (window.lamha) {
    await window.lamha.openWhatsApp();
    return;
  }
  window.open(WHATSAPP_FALLBACK_URL, '_blank', 'noopener,noreferrer');
}
