"use client";
import { createContext, useContext } from "react";
import { num } from "./format";

export type SiteLang = "uz" | "ru" | "en";
type Dict = Record<string, string>;

const uz: Dict = {
  nav_my: "Buyurtmalarim", title: "Telegram Premium va Stars", lead: "Username'ni yozing, Uzcard yoki Humo bilan so'mda to'lang.",
  what: "Nima kerak?", premium: "Premium", stars: "Stars", months: "{n} oy", per_month: "oyiga {p}", other_amount: "Boshqa miqdor", amount_hint: "{min} dan {max} gacha",
  who: "Kimga?", username: "Telegram username", who_hint: "O'zingizniki yoki do'stingizniki. Telegram'da: Sozlamalar, Username.",
  checking: "Tekshirilmoqda…", ok: "Topildi: {name}", ok_plain: "Topildi", unverified: "Hozir tekshirib bo'lmadi. Username to'g'riligiga ishonch hosil qiling.",
  not_found: "Bunday foydalanuvchi topilmadi", has_premium: "Bu akkauntda Premium bor. Muddati tugagach qayta urinib ko'ring.", bad_username: "Username lotin harfi bilan boshlanadi va 5–32 belgidan iborat",
  promo: "Promokod", promo_open: "Promokod kiritish", apply: "Qo'llash", promo_bad: "Bu promokod ishlamaydi", how_pay: "Qanday to'laysiz?", cards: "Uzcard, Humo",
  receipt: "Chek", for: "Kimga", method: "To'lov", total: "Jami", discount: "Chegirma", pay: "{p} to'lash", pay_wait: "To'lov sahifasi ochilmoqda…",
  agree: "To'lash orqali {o} shartlariga rozilik bildirasiz.", oferta: "ommaviy oferta", fill_amount: "Miqdorni kiriting", fill_user: "Username'ni kiriting",
  closed_pay: "Karta bilan to'lov hali ulanmagan. Birozdan keyin qaytib ko'ring.", closed_price: "Narxlar vaqtincha yangilanmoqda. Birozdan keyin qaytib ko'ring.",
  how: "Qanday ishlaydi", h1: "Karta ma'lumotingizni Click yoki Payme sahifasida kiritasiz. Biz uni ko'rmaymiz.", h2: "To'lov tasdiqlangach, sovg'a username'ga yuboriladi. Odatda bir necha daqiqa.", h3: "Yetkazib bo'lmasa, pul kartangizga qaytariladi.",
  q1: "Parol yoki kod so'raysizmi?", a1: "Yo'q. Bizga faqat username kerak. Kod yoki parol so'ragan odam biz emasmiz.", q2: "1 oylik Premium bormi?", a2: "Yo'q. Telegram sovg'a sifatida faqat 3, 6 va 12 oyga ruxsat beradi.",
  q3: "Username'ni xato yozsam-chi?", a3: "To'lovdan oldin ismni ko'rsatamiz, tekshirib oling. Noto'g'ri akkauntga yuborilgan sovg'ani qaytarib bo'lmaydi.", q4: "Pul qachon qaytadi?", a4: "Qaytarishni shu kuni rasmiylashtiramiz. Bank kartaga tushirishiga bir necha kun ketishi mumkin.",
  faq: "Savollar", order: "Buyurtma {id}", st_awaiting_payment: "To'lov kutilmoqda", st_paid: "To'lov qabul qilindi", st_processing: "Yuborilmoqda", st_completed: "Yetkazildi",
  st_failed: "Yetkazib bo'lmadi", st_needs_review: "Operator tekshirmoqda", st_refund_pending: "Pul qaytarilmoqda", st_refunded: "Pul qaytarildi", st_expired: "Muddati o'tdi", st_cancelled: "Bekor qilindi",
  d_awaiting_payment: "To'lagan bo'lsangiz, sahifa o'zi yangilanadi.", d_paid: "Navbatga qo'yildi, hozir yuboramiz.", d_processing: "Odatda bir necha daqiqa oladi. Sahifani yopsangiz ham bo'ladi.", d_completed: "Sovg'a akkauntga yuborildi. Telegram'ni tekshiring.",
  d_failed: "Pulni qaytarish boshlanmoqda.", d_needs_review: "Yetkazish natijasi aniq emas. Operator qo'lda tekshiryapti, pulingiz yo'qolmaydi.", d_refund_pending: "Qaytarishni operator rasmiylashtiryapti.", d_refunded: "Bank kartangizga tushirishiga bir necha kun ketishi mumkin.",
  d_expired: "To'lov kelmadi. Yangi buyurtma bering.", d_cancelled: "Bu buyurtma yopilgan.", pay_now: "To'lovga o'tish", follow: "Telegram'da kuzatish", support: "Yordam", fiscal: "Fiskal chek", again: "Yangi buyurtma",
  keep_link: "Bu sahifa havolasini saqlab qo'ying: buyurtma faqat shu orqali ochiladi.", no_order: "Buyurtma topilmadi. Havolani to'liq nusxalaganingizni tekshiring.", my_empty: "Bu brauzerda hali buyurtma yo'q.", my_note: "Faqat shu brauzerda berilgan buyurtmalar ko'rinadi.",
  privacy: "Maxfiylik", contacts: "Aloqa", offer: "Ommaviy oferta", disclaimer: "Soft-tg-Market mustaqil xizmat. Telegram kompaniyasiga aloqador emas.", seller: "Sotuvchi", inn: "STIR", phone: "Telefon", email: "Email", address: "Manzil", no_seller: "Sotuvchi ma'lumotlari hali kiritilmagan.",
  error: "Xatolik yuz berdi. Qayta urinib ko'ring.", offline: "Internet aloqasini tekshirib, qayta urinib ko'ring.", retry: "Qayta urinish", loading: "Yuklanmoqda…",
  err_RATE_LIMITED: "Juda ko'p urinish. Bir daqiqadan keyin qayta urinib ko'ring.", err_MAINTENANCE: "Texnik ishlar ketmoqda. Birozdan keyin qaytib ko'ring.", err_RATE_UNAVAILABLE: "Narxlar vaqtincha yangilanmoqda. Birozdan keyin urinib ko'ring.", err_METHOD_DISABLED: "Bu to'lov usuli hozir ishlamayapti. Boshqasini tanlang.",
  err_PLAN_UNAVAILABLE: "Bu tarif hozir mavjud emas.", err_RECIPIENT_INVALID: "Bunday foydalanuvchi topilmadi", err_ALREADY_PREMIUM: "Bu akkauntda Premium allaqachon bor.",
};
const ru: Dict = {
  nav_my: "Мои заказы", title: "Telegram Premium и Stars", lead: "Укажите username и оплатите в сумах картой Uzcard или Humo.",
  what: "Что нужно?", months: "{n} мес.", per_month: "{p} в месяц", other_amount: "Другое количество", amount_hint: "от {min} до {max}",
  who: "Для кого?", username: "Username в Telegram", who_hint: "Свой или друга. В Telegram: Настройки, Имя пользователя.",
  checking: "Проверяем…", ok: "Найден: {name}", ok_plain: "Найден", unverified: "Сейчас проверить не удалось. Убедитесь, что username верный.",
  not_found: "Такой пользователь не найден", has_premium: "У этого аккаунта есть Premium. Попробуйте, когда он закончится.", bad_username: "Username начинается с латинской буквы и содержит 5–32 символа",
  promo: "Промокод", promo_open: "Ввести промокод", apply: "Применить", promo_bad: "Этот промокод не действует", how_pay: "Как платите?",
  receipt: "Чек", for: "Кому", method: "Оплата", total: "Итого", discount: "Скидка", pay: "Оплатить {p}", pay_wait: "Открываем страницу оплаты…",
  agree: "Оплачивая, вы принимаете условия: {o}.", oferta: "публичная оферта", fill_amount: "Укажите количество", fill_user: "Укажите username",
  closed_pay: "Оплата картой ещё не подключена. Зайдите немного позже.", closed_price: "Цены временно обновляются. Зайдите немного позже.",
  how: "Как это работает", h1: "Данные карты вы вводите на странице Click или Payme. Мы их не видим.", h2: "После оплаты подарок уходит на username. Обычно это занимает несколько минут.", h3: "Если доставить не удалось, деньги вернутся на карту.",
  q1: "Вы просите пароль или код?", a1: "Нет. Нам нужен только username. Если кто-то просит код или пароль, это не мы.", q2: "Есть Premium на 1 месяц?", a2: "Нет. Telegram разрешает дарить только 3, 6 и 12 месяцев.",
  q3: "Что если я ошибусь в username?", a3: "Перед оплатой мы показываем имя, проверьте его. Подарок, отправленный не тому аккаунту, вернуть нельзя.", q4: "Когда вернутся деньги?", a4: "Возврат оформляем в тот же день. Банк может зачислять несколько дней.",
  faq: "Вопросы", order: "Заказ {id}", st_awaiting_payment: "Ожидает оплаты", st_paid: "Оплата получена", st_processing: "Отправляем", st_completed: "Доставлено",
  st_failed: "Не удалось доставить", st_needs_review: "Проверяет оператор", st_refund_pending: "Возврат оформляется", st_refunded: "Деньги возвращены", st_expired: "Срок истёк", st_cancelled: "Отменён",
  d_awaiting_payment: "Если вы уже оплатили, страница обновится сама.", d_paid: "Заказ в очереди, сейчас отправим.", d_processing: "Обычно занимает несколько минут. Страницу можно закрыть.", d_completed: "Подарок отправлен на аккаунт. Проверьте Telegram.",
  d_failed: "Начинаем возврат денег.", d_needs_review: "Результат доставки неясен. Оператор проверяет вручную, ваши деньги не пропадут.", d_refund_pending: "Возврат оформляет оператор.", d_refunded: "Банк может зачислять деньги несколько дней.",
  d_expired: "Оплата не поступила. Оформите новый заказ.", d_cancelled: "Этот заказ закрыт.", pay_now: "Перейти к оплате", follow: "Следить в Telegram", support: "Помощь", fiscal: "Фискальный чек", again: "Новый заказ",
  keep_link: "Сохраните ссылку на эту страницу: заказ открывается только по ней.", no_order: "Заказ не найден. Проверьте, что ссылка скопирована полностью.", my_empty: "В этом браузере ещё нет заказов.", my_note: "Видны только заказы, оформленные в этом браузере.",
  privacy: "Конфиденциальность", contacts: "Контакты", offer: "Публичная оферта", disclaimer: "Soft-tg-Market — независимый сервис, не связанный с компанией Telegram.", seller: "Продавец", inn: "ИНН", phone: "Телефон", address: "Адрес", no_seller: "Данные продавца ещё не заполнены.",
  error: "Произошла ошибка. Попробуйте ещё раз.", offline: "Проверьте интернет и попробуйте ещё раз.", retry: "Повторить", loading: "Загрузка…",
  err_RATE_LIMITED: "Слишком много попыток. Повторите через минуту.", err_MAINTENANCE: "Идут технические работы. Зайдите немного позже.", err_RATE_UNAVAILABLE: "Цены временно обновляются. Попробуйте чуть позже.", err_METHOD_DISABLED: "Этот способ оплаты сейчас не работает. Выберите другой.",
  err_PLAN_UNAVAILABLE: "Этот тариф сейчас недоступен.", err_RECIPIENT_INVALID: "Такой пользователь не найден", err_ALREADY_PREMIUM: "У этого аккаунта уже есть Premium.",
};
const en: Dict = {
  nav_my: "My orders", title: "Telegram Premium and Stars", lead: "Enter a username and pay in so'm with Uzcard or Humo.",
  what: "What do you need?", months: "{n} months", per_month: "{p} a month", other_amount: "Another amount", amount_hint: "{min} to {max}",
  who: "Who is it for?", username: "Telegram username", who_hint: "Yours or a friend's. In Telegram: Settings, Username.",
  checking: "Checking…", ok: "Found: {name}", ok_plain: "Found", unverified: "We can't check it right now. Make sure the username is right.",
  not_found: "No such user", has_premium: "This account has Premium. Try again when it ends.", bad_username: "A username starts with a Latin letter and has 5–32 characters",
  promo: "Promo code", promo_open: "Enter a promo code", apply: "Apply", promo_bad: "This promo code doesn't work", how_pay: "How will you pay?",
  receipt: "Receipt", for: "For", method: "Payment", total: "Total", discount: "Discount", pay: "Pay {p}", pay_wait: "Opening the payment page…",
  agree: "By paying you accept the {o}.", oferta: "public offer", fill_amount: "Enter an amount", fill_user: "Enter a username",
  closed_pay: "Card payments are not connected yet. Please come back later.", closed_price: "Prices are being updated. Please come back shortly.",
  how: "How it works", h1: "You enter your card on the Click or Payme page. We never see it.", h2: "Once the payment is confirmed, the gift is sent to the username. This usually takes a few minutes.", h3: "If it can't be delivered, the money goes back to your card.",
  q1: "Do you ask for a password or code?", a1: "No. We only need the username. Anyone asking for a code or password is not us.", q2: "Is there 1-month Premium?", a2: "No. Telegram only allows gifts of 3, 6 and 12 months.",
  q3: "What if I mistype the username?", a3: "We show the name before you pay, so check it. A gift sent to the wrong account can't be taken back.", q4: "When do refunds arrive?", a4: "We start the refund the same day. The bank may take a few days.",
  faq: "Questions", order: "Order {id}", st_awaiting_payment: "Waiting for payment", st_paid: "Payment received", st_processing: "Sending", st_completed: "Delivered",
  st_failed: "Couldn't deliver", st_needs_review: "Being checked by an operator", st_refund_pending: "Refund in progress", st_refunded: "Refunded", st_expired: "Expired", st_cancelled: "Cancelled",
  d_awaiting_payment: "If you have paid, this page updates by itself.", d_paid: "Your order is in the queue.", d_processing: "This usually takes a few minutes. You can close the page.", d_completed: "The gift was sent to the account. Check Telegram.",
  d_failed: "We are starting the refund.", d_needs_review: "The delivery result is unclear. An operator is checking it; your money is safe.", d_refund_pending: "An operator is processing the refund.", d_refunded: "The bank may take a few days to credit your card.",
  d_expired: "No payment arrived. Please place a new order.", d_cancelled: "This order is closed.", pay_now: "Go to payment", follow: "Follow in Telegram", support: "Help", fiscal: "Fiscal receipt", again: "New order",
  keep_link: "Save this page's link: it is the only way to open the order.", no_order: "Order not found. Check that you copied the whole link.", my_empty: "No orders in this browser yet.", my_note: "Only orders placed in this browser are shown.",
  privacy: "Privacy", contacts: "Contacts", offer: "Public offer", disclaimer: "Soft-tg-Market is an independent service and is not affiliated with Telegram.", seller: "Seller", inn: "Tax ID", phone: "Phone", address: "Address", no_seller: "Seller details have not been filled in yet.",
  error: "Something went wrong. Please try again.", offline: "Check your internet connection and try again.", retry: "Try again", loading: "Loading…",
  err_RATE_LIMITED: "Too many attempts. Try again in a minute.", err_MAINTENANCE: "Maintenance in progress. Please come back shortly.", err_RATE_UNAVAILABLE: "Prices are being updated. Please try again shortly.", err_METHOD_DISABLED: "This payment method isn't working right now. Choose the other one.",
  err_PLAN_UNAVAILABLE: "This plan isn't available right now.", err_RECIPIENT_INVALID: "No such user", err_ALREADY_PREMIUM: "This account already has Premium.",
};
const DICTS: Record<SiteLang, Dict> = { uz, ru, en };

const SUM: Record<SiteLang, string> = { uz: "so'm", ru: "сум", en: "UZS" };
const money = (lang: SiteLang) => (v: number) => `${num(v)}\u00a0${SUM[lang]}`;

export type T = (key: string, vars?: Record<string, string | number>) => string;
export function makeSiteT(lang: SiteLang): T {
  return (key, vars) => {
    let s = DICTS[lang][key] ?? uz[key] ?? key;
    for (const [k, v] of Object.entries(vars ?? {})) s = s.replaceAll(`{${k}}`, String(v));
    return s;
  };
}
export const SiteContext = createContext<{ lang: SiteLang; setLang: (l: SiteLang) => void; t: T }>({ lang: "uz", setLang: () => {}, t: makeSiteT("uz") });
export const useSite = () => {
  const site = useContext(SiteContext);
  return { ...site, uzs: money(site.lang) };
};

/* ---------- API ---------- */
export class SiteError extends Error {
  constructor(public status: number, public code: string) { super(code); }
}
const BASE = process.env.NEXT_PUBLIC_API_BASE ?? "/api";
export async function web<R>(path: string, body?: unknown, key?: string): Promise<R> {
  let res: Response;
  try {
    res = await fetch(`${BASE}/v1/web${path}`, body === undefined ? { credentials: "same-origin" } : {
      method: "POST", credentials: "same-origin", body: JSON.stringify(body),
      headers: { "Content-Type": "application/json", ...(key ? { "Idempotency-Key": key } : {}) },
    });
  } catch { throw new SiteError(0, "OFFLINE"); }
  const json = await res.json().catch(() => null);
  if (!res.ok) throw new SiteError(res.status, json?.error?.code ?? "ERROR");
  return json as R;
}
export const errorText = (t: T, e: unknown) => {
  const code = e instanceof SiteError ? e.code : "ERROR";
  if (code === "OFFLINE") return t("offline");
  return t(`err_${code}`) !== `err_${code}` ? t(`err_${code}`) : t("error");
};

export interface SiteCatalog {
  methods: { click: boolean; payme: boolean }; stars_max: number;
  plans: { id: number; months: number; badge: string | null; price_uzs: number }[];
  star_packages: { amount: number; popular: boolean; price_uzs: number }[];
}
export interface SiteOrder {
  token: string; public_id: string; status: string; product: "premium" | "stars"; months: number | null; stars: number | null; username: string;
  amount_uzs: number; method: "click" | "payme"; pay_url: string | null; receipt_url: string | null; follow_url: string | null; created_at: string;
}
export interface SiteInfo { seller: Record<"name" | "inn" | "address" | "phone" | "email", string>; support_username: string; bot_username: string }
