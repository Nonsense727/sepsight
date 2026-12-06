# MIMIC-IV ба eICU-CRD-д хандах заавар (багт зориулав)

_2026-12-02. Эх сурвалжийг доор жагсаасан. Нөхцөл өөрчлөгдөж болох тул өргөдөл гаргахаасаа өмнө PhysioNet хуудсыг дахин шалгаарай._

## Товчоор
- MIMIC-IV болон eICU-CRD хоёулаа **үнэгүй**. Гэхдээ **хүн бүр өөрөө** итгэмжлэл авах ёстой.
- Хандах эрхээ багийн бусад гишүүнтэй **хуваалцахыг хориглодог**.
- Нэг итгэмжлэлээр хоёр өгөгдлийн санд хоёуланд нь хандана. Зөвхөн өгөгдлийн сан тус бүрийн DUA-д тусад нь гарын үсэг зурна.
- **Хугацаа:** PhysioNet 2026-06-18-нд ажилтны өөрчлөлтөөс болж итгэмжлэлийн өргөдөл "мэдэгдэхүйц хоцорно" гэж мэдэгдсэн. Түргэвчилсэн хяналт байхгүй. **Өнөөдөр эхлүүлээрэй.**

## Хэн өргөдөл гаргах вэ
- MIMIC/eICU өгөгдөлтэй шууд ажиллах гишүүн бүр: өгөгдөл боловсруулах, загвар сургах хүмүүс. Хамгийн багадаа 2 хүн, нэг нь хоцорвол нөгөө нь үргэлжлүүлэх боломжтой.
- Зөвхөн UI, демо дээр ажиллах гишүүдэд шаардлагагүй. Гэхдээ тэдэнд түүхий өгөгдөл үзүүлж болохгүй.

## Алхам 1. PhysioNet бүртгэл үүсгэх (5 минут)
1. https://physionet.org руу орж **Create an account** дарна.
2. **Их сургуулийн имэйл**ээ үндсэн имэйл болгоно. PhysioNet үүнийг өргөдөл амжилттай болоход тустай гэж зөвлөдөг.
3. Нэрээ паспорт эсвэл оюутны үнэмлэх дээрхтэй ижил бичнэ.

## Алхам 2. CITI сургалт (хэдэн цаг)
Албан ёсны заавар: https://physionet.org/about/citi-course/
1. CITI Program сайтад бүртгүүлнэ.
2. **My Courses → Add affiliation** дарж **"Massachusetts Institute of Technology Affiliates"**-ийг сонгоно.
   - Энэ нь MIT-ийн бус хүмүүст зориулагдсан. **Independent learner гэж бүү бүртгүүл**, нэмэлт төлбөртэй.
3. Маягтад өөрийн их сургуулийн хаягийг оруулна. MIT-ийн хаяг шаардлагагүй.
4. Асуулгын 1, 2, 3-р асуултад хариулж, 5-р асуултын "Conflicts of Interest" хэсэгт **"Yes"** гэж сонгоно.
5. **"Data or Specimens Only Research"** болон **"Conflicts of Interest"** модулиудыг дуусгана.
6. **Records → Completion Record → View-Print-Share → view/print** дарж **completion report**-ийг PDF-ээр татна.
   - ⚠️ **Гэрчилгээ (certificate) биш, completion report** хэрэгтэй. Энэ нь хамгийн түгээмэл алдаа.

## Алхам 3. Итгэмжлэлийн өргөдөл (30 минут)
PhysioNet-д нэвтэрч **Settings → Credentialing** хэсэгт орно.
1. Хувийн мэдээлэл, байгууллага (их сургууль), албан тушаал (оюутан гэх мэт)-аа бөглөнө.
2. **Лавлагаа өгөх хүн (reference):** оюутан бол **удирдагч багшийнхаа** нэр, имэйлийг заавал бичнэ.
   - Өөрийгөө эсвэл хамтран ажиллагч оюутнаа бичиж болохгүй.
   - Багшдаа PhysioNet-ээс имэйл ирэхийг урьдчилан хэлж, **хурдан хариу өгөхийг** хүс.
3. **Судалгааны зорилго:** доорх загварыг ашиглаж болно (англиар).
4. CITI completion report-оо хавсаргана.
5. Бүх мэдээллээ шалгаад илгээнэ. Дутуу, буруу өргөдлийг мэдэгдэлгүйгээр хаяж болдог.

**Судалгааны зорилгын загвар:**
> I am a student at [University name], working under the supervision of [Supervisor name]. Our team is developing a research prototype of a clinical decision-support tool for early warning of organ dysfunction in patients with sepsis. We plan to compute hourly SOFA scores from vital signs, laboratory results and medication data, and to train and validate machine learning models that predict an increase in SOFA score within the next 6–12 hours. We will use MIMIC-IV and eICU-CRD only for model development and validation in a research setting. The tool is not intended for diagnosis or clinical use. All data will be stored and analyzed locally in accordance with the PhysioNet Data Use Agreement, and will not be shared with anyone who is not credentialed.

## Алхам 4. Хүлээх
- PhysioNet-ийн FAQ-д 1–2 долоо хоног гэж заасан. Гэхдээ 2026 оны 6-р сарын мэдэгдлийн дагуу **илүү удаан** байж магадгүй.
- Багшаас лавлагааны имэйлд хариулсан эсэхийг асуугаарай.

## Алхам 5. Зөвшөөрөл авсны дараа: DUA-д гарын үсэг зурах
1. https://physionet.org/content/mimiciv/ хуудасны доод хэсэгт **Files** хэсэгт очиж **DUA-д гарын үсэг** зурна.
2. https://physionet.org/content/eicu-crd/ дээр **тусад нь** гарын үсэг зурна.
3. Дараа нь локал компьютер руу татах эсвэл Google BigQuery зэрэг cloud-оор хандана. PhysioNet cloud хандалтыг санал болгодог.

## ⚠️ Заавал мөрдөх дүрэм (DUA)
1. **Хандах эрхээ хуваалцахгүй.** Нууц үг, татсан файлаа итгэмжлэлгүй хүнд өгөхгүй.
2. **Онлайн LLM үйлчилгээнд (ChatGPT, Claude гэх мэт) түүхий өгөгдөл оруулахгүй.**
   - PhysioNet-ийн 2025-09-24-ний бодлогоор зөвхөн өгөгдөл хадгалахгүй, сургалтад ашиглахгүй, хүн хянахгүй байх баталгаатай үйлчилгээг ашиглаж болно.
   - Баталгаажуулж чадахгүй бол **бүү ашигла**. Локал загвар хамгийн найдвартай.
   - Практикт: AI туслах код бичиж болно. Харин MIMIC/eICU-ийн мөрүүдийг AI руу хуулахгүй, AI-аар уншуулахгүй. Скриптээ локалд өөрсдөө ажиллуул.
3. **Өвчтөнийг дахин танихыг оролдохгүй.**
4. **GitHub-д өгөгдөл байршуулахгүй.** `.gitignore`-д `data/` хавтсыг нэм.
5. Нийтлэл, танилцуулгад өгөгдлийн сангийн эх сурвалжийг иш татна.

## Хүлээх хооронд хийх ажил
- SOFA тооцоолох кодоо **eICU demo** (нээлттэй) дээр бичиж туршина. eICU demo нь бүтэн eICU-CRD-тэй ижил бүтэцтэй тул код шууд ажиллана.
- MIMIC-IV-ийн бүтцийг **MIMIC-IV demo** (нээлттэй, 100 өвчтөн) дээр судална.
- Зөвшөөрөл ирэхэд зөвхөн өгөгдлийн замыг сольж ажиллуулна.

## Шалгах хуудас (гишүүн бүр)
- [ ] PhysioNet бүртгэл (их сургуулийн имэйлтэй)
- [ ] CITI: Data or Specimens Only Research + Conflicts of Interest
- [ ] CITI completion report PDF (гэрчилгээ биш)
- [ ] Удирдагч багшдаа лавлагааны талаар хэлсэн
- [ ] Итгэмжлэлийн өргөдөл илгээсэн (огноо: ____)
- [ ] Зөвшөөрөл авсан (огноо: ____)
- [ ] MIMIC-IV DUA гарын үсэг
- [ ] eICU-CRD DUA гарын үсэг

## Эх сурвалж
- CITI сургалтын заавар: https://physionet.org/about/citi-course/
- MIMIC хандалтын заавар: https://mimic.mit.edu/docs/gettingstarted/
- Лавлагааны шаардлага: https://mimic.mit.edu/docs/faq/how-to-get-access.html
- PhysioNet FAQ (хяналтын хугацаа): https://physionet.org/about/faqs/
- 2026 оны хоцролтын мэдэгдэл: https://physionet.org/news/2026/
- LLM ашиглах бодлого (2025-09-24): https://physionet.org/news/post/llm-responsible-use/
- MIMIC-IV: https://physionet.org/content/mimiciv/
- eICU-CRD: https://physionet.org/content/eicu-crd/
