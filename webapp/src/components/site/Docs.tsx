"use client";
import { useSite } from "@/lib/site";
import { useInfo } from "./Chrome";

function Seller() {
  const { t } = useSite();
  const info = useInfo().data;
  if (!info) return <p className="text-muted">{t("loading")}</p>;
  const s = info.seller;
  if (!s.name) return <p className="text-warn">{t("no_seller")}</p>;
  const rows: [string, React.ReactNode][] = [
    [t("seller"), s.name], [t("inn"), s.inn], [t("address"), s.address],
    [t("phone"), s.phone && <a className="underline underline-offset-2" href={`tel:${s.phone.replace(/[^+\d]/g, "")}`}>{s.phone}</a>],
    [t("email"), s.email && <a className="underline underline-offset-2" href={`mailto:${s.email}`}>{s.email}</a>],
    ["Telegram", info.support_username && <a className="underline underline-offset-2" href={`https://t.me/${info.support_username}`}>@{info.support_username}</a>],
  ];
  return <dl className="grid max-w-prose grid-cols-[auto_1fr] gap-x-6 gap-y-2">{rows.filter(([, v]) => v).map(([k, v]) => <div key={k} className="contents"><dt className="text-muted">{k}</dt><dd>{v}</dd></div>)}</dl>;
}

const OFERTA: Record<"uz" | "ru", [string, string[]][]> = {
  uz: [
    ["1. Umumiy qoidalar", ["Bu hujjat quyida ko'rsatilgan sotuvchining rasmiy taklifi (ommaviy oferta). Buyurtma uchun to'lov qilinishi taklif to'liq qabul qilinganini bildiradi.", "Soft-tg-Market mustaqil xizmat bo'lib, Telegram kompaniyasining vakili yoki hamkori emas."]],
    ["2. Xizmat predmeti", ["Sotuvchi xaridor ko'rsatgan Telegram akkauntiga (username) Telegram Premium obunasini yoki Telegram Stars'ni sovg'a sifatida yuborishni tashkil qiladi.", "Premium 3, 6 yoki 12 oyga beriladi. Stars kamida 50 dona buyurtma qilinadi."]],
    ["3. Narx va to'lov", ["Narx buyurtma vaqtida saytda so'mda ko'rsatiladi. Buyurtma yaratilgach narx o'zgarmaydi.", "To'lov Click yoki Payme to'lov tizimi orqali amalga oshiriladi. Karta ma'lumotlari sotuvchiga berilmaydi."]],
    ["4. Bajarish muddati", ["Buyurtma to'lov tasdiqlangach avtomatik bajariladi, odatda bir necha daqiqada. Texnik sabablarga ko'ra kechiksa, xaridor holatni buyurtma sahifasida ko'radi."]],
    ["5. Xaridorning javobgarligi", ["Xaridor username to'g'riligi uchun javob beradi. To'lovdan oldin ko'rsatilgan ismni tekshirish kerak.", "Xaridor ko'rsatgan akkauntga yetkazilgan sovg'ani qaytarib olish texnik jihatdan mumkin emas."]],
    ["6. Pulni qaytarish", ["Buyurtma bajarilmasa, to'langan summa to'liq hajmda to'lov qilingan kartaga qaytariladi. Mablag'ning kartaga tushish muddati bankka bog'liq.", "Bajarilgan buyurtma uchun pul qaytarilmaydi, qonunda ko'zda tutilgan holatlar bundan mustasno."]],
    ["7. Nizolar", ["Tomonlar nizoni avval yozishma orqali hal qiladi. Kelishuv bo'lmasa, nizo O'zbekiston Respublikasi qonunchiligiga muvofiq ko'rib chiqiladi."]],
  ],
  ru: [
    ["1. Общие положения", ["Этот документ является официальным предложением (публичной офертой) указанного ниже продавца. Оплата заказа означает полное принятие оферты.", "Soft-tg-Market — независимый сервис, не являющийся представителем или партнёром компании Telegram."]],
    ["2. Предмет", ["Продавец организует отправку подписки Telegram Premium или Telegram Stars в подарок на указанный покупателем аккаунт Telegram (username).", "Premium предоставляется на 3, 6 или 12 месяцев. Минимальный заказ Stars — 50 штук."]],
    ["3. Цена и оплата", ["Цена указывается на сайте в сумах в момент заказа и после его создания не меняется.", "Оплата проходит через платёжные системы Click или Payme. Данные карты продавцу не передаются."]],
    ["4. Срок исполнения", ["Заказ исполняется автоматически после подтверждения оплаты, обычно в течение нескольких минут. При задержке по техническим причинам статус виден на странице заказа."]],
    ["5. Ответственность покупателя", ["Покупатель отвечает за правильность username и до оплаты проверяет показанное имя.", "Подарок, доставленный на указанный покупателем аккаунт, технически нельзя отозвать."]],
    ["6. Возврат денег", ["Если заказ не исполнен, оплаченная сумма полностью возвращается на карту, с которой прошла оплата. Срок зачисления зависит от банка.", "За исполненный заказ деньги не возвращаются, кроме случаев, предусмотренных законом."]],
    ["7. Споры", ["Стороны сначала решают спор перепиской. Если согласия нет, спор рассматривается по законодательству Республики Узбекистан."]],
  ],
};
const PRIVACY: Record<"uz" | "ru", [string, string[]][]> = {
  uz: [
    ["Nimalarni saqlaymiz", ["Siz yozgan Telegram username, buyurtma mazmuni, summa, to'lov holati va vaqti. Ro'yxatdan o'tish, telefon raqami yoki parol so'ralmaydi."]],
    ["Karta ma'lumotlari", ["Karta raqamini Click yoki Payme sahifasida kiritasiz. U bizga kelmaydi va bizda saqlanmaydi."]],
    ["Kimga beramiz", ["Username oluvchini tekshirish va sovg'ani yuborish uchun Fragment (Telegram) tizimiga uzatiladi. To'lov raqami va summa Click yoki Payme'ga uzatiladi. Reklama maqsadida hech kimga berilmaydi."]],
    ["Cookie", ["Buyurtmalaringizni shu brauzerda ko'rsatish uchun bitta texnik cookie ishlatiladi. Kuzatuv va reklama cookie'lari yo'q."]],
    ["O'chirish", ["Ma'lumotlaringizni o'chirishni quyidagi aloqa orqali so'rashingiz mumkin. Moliyaviy yozuvlar qonunda belgilangan muddatgacha saqlanadi."]],
  ],
  ru: [
    ["Что мы храним", ["Указанный вами username Telegram, состав заказа, сумму, статус и время оплаты. Регистрация, телефон и пароль не нужны."]],
    ["Данные карты", ["Номер карты вы вводите на странице Click или Payme. К нам он не поступает и у нас не хранится."]],
    ["Кому передаём", ["Username передаётся в систему Fragment (Telegram) для проверки получателя и отправки подарка. Номер платежа и сумма передаются в Click или Payme. В рекламных целях данные не передаются."]],
    ["Cookie", ["Используется один технический cookie, чтобы показывать ваши заказы в этом браузере. Рекламных и следящих cookie нет."]],
    ["Удаление", ["Вы можете попросить удалить данные по контактам ниже. Финансовые записи хранятся в течение установленного законом срока."]],
  ],
};

function Doc({ title, parts }: { title: string; parts: [string, string[]][] }) {
  return (
    <article className="prose-doc pt-3">
      <h1 className="text-3xl font-bold tracking-tight">{title}</h1>
      {parts.map(([h, ps]) => <section key={h}><h2>{h}</h2>{ps.map((p) => <p key={p}>{p}</p>)}</section>)}
      <div className="mt-8"><Seller /></div>
    </article>
  );
}
export function Oferta() { const { t, lang } = useSite(); return <Doc title={t("offer")} parts={OFERTA[lang === "ru" ? "ru" : "uz"]} />; }
export function Privacy() { const { t, lang } = useSite(); return <Doc title={t("privacy")} parts={PRIVACY[lang === "ru" ? "ru" : "uz"]} />; }
export function Contacts() { const { t } = useSite(); return <Doc title={t("contacts")} parts={[]} />; }
