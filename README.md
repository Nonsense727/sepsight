# SepSight: сепсисийн эрт сэрэмжлүүлгийн демо

Capstone төсөл. Онош тавихгүй, эмчилгээ санал болгохгүй, зөвхөн шийдвэр дэмжих систем.

Контейнер дотор edge gateway (FastAPI + HL7/MLLP) болон хоёр mock монитор ажиллана. Mock нь
PhysioNet/CinC Challenge 2019-ийн B эмнэлгийн нээлттэй өгөгдлийг (CC BY 4.0, сургалтад ороогүй эмнэлэг)
HL7 ORU^R01 болон сувилагчийн оруулга хэлбэрээр дахин тоглуулна. 1 симуляцийн цаг = 30 секунд.

Эх код: https://github.com/Nonsense727/sepsight
Өгөгдөл: Reyna et al., PhysioNet Challenge 2019, https://physionet.org/content/challenge-2019/
