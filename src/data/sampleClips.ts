import type { ClipItem, PipelineStageState } from '../types/app';

export const SAMPLE_STAGES: PipelineStageState[] = [
  { id: 'ingest', status: 'completed', progress: 100, detail: 'FFprobe OK • 06:14' },
  { id: 'transcribe', status: 'completed', progress: 100, detail: '1,142 words' },
  { id: 'select_clips', status: 'running', progress: 68, detail: 'Scoring hooks...' },
  { id: 'captions', status: 'pending', progress: 0, detail: 'ASS queued' },
  { id: 'render', status: 'pending', progress: 0, detail: 'FFmpeg queued' },
];

export const SAMPLE_CLIPS: ClipItem[] = [
  {
    id: 'clip-1',
    title: 'لماذا تفشل أغلب مشاريع البودكاست في البداية؟',
    hook: 'المشكل ماشي فالميكروفون، المشكل فالاستمرارية...',
    reason: 'Strong opening hook with clear punchline in Moroccan Darija.',
    score: 94,
    startSec: 42,
    endSec: 86,
    captionText: 'المشكل ماشي فالميكروفون، المشكل الحقيقي هو الاستمرارية كل أسبوع.',
  },
  {
    id: 'clip-2',
    title: 'كيف تختار ضيفاً يضيف قيمة حقيقية للجمهور',
    hook: 'أحسن حلقة هي اللي كيخرج منها المستمع بفكرة وحدة يطبقها.',
    reason: 'Actionable takeaway with high speech energy.',
    score: 89,
    startSec: 135,
    endSec: 179,
    captionText: 'أحسن حلقة هي اللي كيخرج منها المستمع بفكرة وحدة واضحة يقدر يطبقها.',
  },
  {
    id: 'clip-3',
    title: 'أكبر خطأ في مونتاج المقاطع القصيرة',
    hook: 'إلى ما شديتيش الانتباه فأول ثانيتين، الفيديو كيدوز.',
    reason: 'Direct practical tip tailored to short-form retention.',
    score: 86,
    startSec: 212,
    endSec: 249,
    captionText: 'إلى ما شديتيش انتباه المشاهد فأول ثانيتين، راه كيدوز للفيديو الموالي.',
  },
  {
    id: 'clip-4',
    title: 'تنظيم وقت التسجيل مع العمل اليومي',
    hook: 'ساعة وحدة فالسيمانة كافية إلى كانت منظمة مزيان.',
    reason: 'Relatable workflow insight for solo podcasters.',
    score: 82,
    startSec: 274,
    endSec: 311,
    captionText: 'ساعة وحدة فالأسبوع كافية باش تصاوب محتوى زوين إلى كانت منظمة.',
  },
  {
    id: 'clip-5',
    title: 'نصيحة للبدء بأقل إمكانيات',
    hook: 'بدا بالتيليفون ديالك دابا، وما تسناش الستوديو المثالي.',
    reason: 'Inspirational closing statement with clean sentence boundary.',
    score: 80,
    startSec: 328,
    endSec: 364,
    captionText: 'بدا بالهاتف ديالك دابا، وما تسناش تجهز ستوديو كامل عاد تبدا.',
  },
];
