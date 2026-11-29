import type { DialectId, Locale, PipelineStageId, ScreenId } from '../types/app';

export interface TranslationBundle {
  dir: 'rtl' | 'ltr';
  brandName: string;
  brandTagline: string;
  header: {
    devButton: string;
    screenPreviewLabel: string;
  };
  screens: Record<ScreenId, string>;
  preload: {
    title: string;
    subtitle: string;
    checking: string;
    skipToApp: string;
  };
  upload: {
    heading: string;
    subheading: string;
    sourceFileTab: string;
    sourceYoutubeTab: string;
    dropTitle: string;
    dropHint: string;
    browseButton: string;
    youtubePlaceholder: string;
    youtubeHint: string;
    selectedFileLabel: string;
    clearFile: string;
    dialectLabel: string;
    orDivider: string;
    dialects: Record<DialectId, string>;
    limitsLine: string;
    overLimitError: string;
    startButton: string;
    emptyInputError: string;
    openSettingsButton: string;
  };
  processing: {
    heading: string;
    overallProgress: string;
    cancelButton: string;
    statusDone: string;
    statusRunning: string;
    statusPending: string;
    backgroundNote: string;
    stages: Record<PipelineStageId, { title: string; description: string }>;
  };
  review: {
    heading: string;
    clipsCountLabel: string;
    previewPlaceholder: string;
    aspectBadge: string;
    captionEditorLabel: string;
    captionEditorHint: string;
    rerenderClipButton: string;
    rerenderSavedNote: string;
    saveClipButton: string;
    zipAllButton: string;
    newEpisodeButton: string;
    scoreLabel: string;
    durationLabel: string;
    reasonLabel: string;
  };
  developer: {
    aboutHeading: string;
    devName: string;
    devRole: string;
    aboutBody: string;
    contactEmailLabel: string;
    whatsappCta: string;
    heading: string;
    apiKeyLabel: string;
    apiKeyPlaceholder: string;
    apiKeyHint: string;
    apiKeyActive: string;
    keyMissing: string;
    localModeNotice: string;
    modeTitle: string;
    costNote: string;
    getKeyButton: string;
    invalidKeyError: string;
    saveFailedError: string;
    removeKeyButton: string;
    keyRemovedNotice: string;
    saveButton: string;
    savedNotice: string;
    openLogsButton: string;
    environmentTitle: string;
    appVersionLabel: string;
    platformLabel: string;
    userDataLabel: string;
    hardwareIdLabel: string;
  };
}

export const TRANSLATIONS: Record<Locale, TranslationBundle> = {
  ar: {
    dir: 'rtl',
    brandName: 'لمحة',
    brandTagline: 'مقاطع بودكاست عمودية باللهجة العربية',
    header: {
      devButton: 'الإعدادات',
      screenPreviewLabel: 'التنقل',
    },
    screens: {
      preload: 'التحميل',
      upload: 'الرئيسية',
      processing: 'المعالجة',
      review: 'مراجعة المقاطع',
      developer: 'الإعدادات',
    },
    preload: {
      title: 'جاري تهيئة لمحة...',
      subtitle: 'التحقق من مكونات المعالجة المحلية',
      checking: 'فحص FFmpeg وقاعدة البيانات المحلية',
      skipToApp: 'المتابعة إلى الواجهة الرئيسية',
    },
    upload: {
      heading: 'حوّل حلقتك الطويلة إلى مقاطع جاهزة للنشر',
      subheading:
        'اختر ملف فيديو محلياً أو رابط يوتيوب لاستخراج 5 إلى 10 مقاطع عمودية (9:16) مع ترجمة عربية متحركة مدمجة.',
      sourceFileTab: 'ملف محلي',
      sourceYoutubeTab: 'رابط يوتيوب',
      dropTitle: 'اسحب الملف إلى هنا',
      dropHint: 'يدعم MP4, MOV, MKV, WEBM',
      browseButton: 'اختيار ملف',
      youtubePlaceholder: 'https://www.youtube.com/watch?v=...',
      youtubeHint: 'سيتم التحقق من مدة الفيديو وحجمه محلياً قبل التنزيل',
      selectedFileLabel: 'الملف المختار:',
      clearFile: 'إزالة',
      dialectLabel: 'لهجة الحلقة',
      orDivider: 'أو',
      dialects: {
        darija: 'الدارجة المغربية',
        msa: 'العربية الفصحى',
        gulf: 'اللهجة الخليجية',
        egyptian: 'اللهجة المصرية',
        levantine: 'اللهجة الشامية',
      },
      limitsLine: 'المدة القصوى ساعتان، والحجم الأقصى 2 غيغابايت',
      overLimitError:
        'يتجاوز هذا الملف الحد التقني (المدة القصوى ساعتان والحجم الأقصى 2 غيغابايت).',
      startButton: 'إنشاء المقاطع',
      emptyInputError: 'يرجى اختيار ملف فيديو أو إدخال رابط يوتيوب أولاً.',
      openSettingsButton: 'فتح الإعدادات',
    },
    processing: {
      heading: 'جارٍ تجهيز مقاطعك',
      overallProgress: 'التقدم الإجمالي',
      cancelButton: 'العودة إلى الرئيسية',
      statusDone: 'تم',
      statusRunning: 'جار العمل',
      statusPending: 'بالانتظار',
      backgroundNote:
        'يمكنك مغادرة الصفحة، وستجد النتيجة في مشاريعي عند الانتهاء.',
      stages: {
        ingest: {
          title: 'رفع الملف',
          description: 'فحص المدة والجودة عبر FFprobe واستخراج الصوت محلياً',
        },
        transcribe: {
          title: 'التفريغ الصوتي',
          description: 'توليد الطوابع الزمنية على مستوى الكلمة حسب اللهجة المختارة',
        },
        select_clips: {
          title: 'اختيار أفضل اللحظات',
          description: 'استخراج 5 إلى 10 لحظات جذابة دون تداخل وببدايات ونهايات سليمة',
        },
        captions: {
          title: 'تنسيق الترجمة المتحركة',
          description: 'إنشاء ملفات ASS بتشكيل عربي سليم وتمييز الكلمة النشطة',
        },
        render: {
          title: 'إضافة الكابشن وتصدير المقاطع',
          description: 'قص مركزي ودمج الترجمة وموازنة الصوت محلياً عبر FFmpeg',
        },
      },
    },
    review: {
      heading: 'مراجعة المقاطع',
      clipsCountLabel: 'المقاطع الجاهزة',
      previewPlaceholder: 'معاينة الفيديو المصدّر ستظهر هنا في المرحلة 3',
      aspectBadge: '9:16 عمودي • H.264 MP4',
      captionEditorLabel: 'تعديل الكابشن',
      captionEditorHint:
        'التعديل المتاح يقتصر على تصحيح نص الترجمة ثم إعادة تصيير هذا المقطع محلياً.',
      rerenderClipButton: 'حفظ وإعادة التصدير',
      rerenderSavedNote: 'تم تسجيل طلب إعادة التصيير للمقطع (محاكاة في المرحلة 0).',
      saveClipButton: 'تحميل المقطع',
      zipAllButton: 'تحميل الكل (ZIP)',
      newEpisodeButton: 'معالجة حلقة جديدة',
      scoreLabel: 'التقييم',
      durationLabel: 'المدة',
      reasonLabel: 'سبب الاختيار',
    },
    developer: {
      aboutHeading: 'عن المطوّر',
      devName: 'مطوّر لمحة',
      devRole: 'مطوّر تطبيقات الذكاء الاصطناعي',
      aboutBody:
        'لمحة هو تطبيق سطح مكتب يحوّل حلقات البودكاست الطويلة إلى مقاطع قصيرة عمودية (9:16) جاهزة للنشر، مع ترجمة عربية متحركة مدمجة. القص والترجمة والتصيير تتم محلياً ولا يُرفع الفيديو إلى أي خادم. عند استخدام مفتاحك الخاص يُرسل الصوت فقط إلى OpenAI للتفريغ النصي، ثم يعود النص ليكمل التطبيق المعالجة على جهازك.',
      contactEmailLabel: 'البريد الإلكتروني',
      whatsappCta: 'تواصل عبر واتساب',
      heading: 'الإعدادات',
      apiKeyLabel: 'مفتاح OpenAI API',
      apiKeyPlaceholder: 'sk-...',
      apiKeyHint: 'يُشفَّر المفتاح ويُحفظ على جهازك فقط، ولا يُرسل إلى المطوّر ولا يُخزَّن في قاعدة البيانات.',
      apiKeyActive: 'مفتاح OpenAI محفوظ وجاهز للاستخدام',
      keyMissing: 'لم يُضف مفتاح OpenAI بعد',
      localModeNotice:
        'وضع التطوير: التفريغ النصي المحلي مفعّل على هذا الجهاز، لذلك يمكنك إنشاء الفيديوهات دون مفتاح OpenAI ودون أي تكلفة.',
      modeTitle: 'طريقة التفريغ النصي',
      costNote:
        'لمحة مجانية بالكامل، لكن التفريغ واختيار المقاطع يعملان عبر حسابك في OpenAI. تُدفع التكلفة مباشرة من رصيدك هناك (تقريباً 0.006$ لكل دقيقة تفريغ، وتكلفة ضئيلة جداً لاختيار المقاطع). بدون مفتاح لن يبدأ التفريغ النصي.',
      getKeyButton: 'احصل على مفتاح من OpenAI',
      invalidKeyError: 'صيغة المفتاح غير صحيحة. يجب أن يبدأ بـ sk- ويكون كاملاً دون مسافات.',
      saveFailedError: 'تعذر حفظ المفتاح على هذا الجهاز.',
      removeKeyButton: 'حذف المفتاح',
      keyRemovedNotice: 'تم حذف المفتاح من هذا الجهاز',
      saveButton: 'حفظ الإعدادات',
      savedNotice: 'تم الحفظ بنجاح',
      openLogsButton: 'فتح مجلد السجلات',
      environmentTitle: 'معلومات التطبيق',
      appVersionLabel: 'إصدار التطبيق',
      platformLabel: 'النظام والمعمارية',
      userDataLabel: 'مجلد بيانات المستخدم',
      hardwareIdLabel: 'معرّف الجهاز',
    },
  },
  en: {
    dir: 'ltr',
    brandName: 'Lamha',
    brandTagline: 'Vertical Arabic podcast clips, rendered locally',
    header: {
      devButton: 'Settings',
      screenPreviewLabel: 'Navigation',
    },
    screens: {
      preload: 'Preload',
      upload: 'Home',
      processing: 'Processing',
      review: 'Review Clips',
      developer: 'Settings',
    },
    preload: {
      title: 'Initializing Lamha...',
      subtitle: 'Checking local processing components',
      checking: 'Verifying FFmpeg & local SQLite workspace',
      skipToApp: 'Continue to Main Screen',
    },
    upload: {
      heading: 'Turn your long episode into ready-to-post clips',
      subheading:
        'Select a local video file or YouTube URL to generate 5–10 vertical 9:16 clips with burned-in animated Arabic captions.',
      sourceFileTab: 'Local File',
      sourceYoutubeTab: 'YouTube URL',
      dropTitle: 'Drag your file here',
      dropHint: 'Supports MP4, MOV, MKV, WEBM',
      browseButton: 'Choose File',
      youtubePlaceholder: 'https://www.youtube.com/watch?v=...',
      youtubeHint: 'Duration and size are validated locally before download',
      selectedFileLabel: 'Selected file:',
      clearFile: 'Remove',
      dialectLabel: 'Episode Dialect',
      orDivider: 'or',
      dialects: {
        darija: 'Moroccan Darija',
        msa: 'Modern Standard Arabic (MSA)',
        gulf: 'Gulf Arabic',
        egyptian: 'Egyptian Arabic',
        levantine: 'Levantine Arabic',
      },
      limitsLine: 'Maximum duration 2 hours, maximum size 2 GB',
      overLimitError:
        'This file exceeds the technical limit (maximum duration 2 hours and 2 GB).',
      startButton: 'Generate Clips',
      emptyInputError: 'Please choose a video file or enter a YouTube URL first.',
      openSettingsButton: 'Open Settings',
    },
    processing: {
      heading: 'Preparing your clips',
      overallProgress: 'Overall Progress',
      cancelButton: 'Back to Home',
      statusDone: 'Done',
      statusRunning: 'In Progress',
      statusPending: 'Waiting',
      backgroundNote:
        'You can leave this page. Your results will be ready in My Projects when done.',
      stages: {
        ingest: {
          title: 'File Upload',
          description: 'Validate duration/codecs via FFprobe and extract local audio',
        },
        transcribe: {
          title: 'Audio Transcription',
          description: 'Generate word timestamps tuned for the selected Arabic dialect',
        },
        select_clips: {
          title: 'Select Best Moments',
          description: 'Select 5–10 non-overlapping 20–60s clips at sentence boundaries',
        },
        captions: {
          title: 'Animated Arabic Captions',
          description: 'Build ASS subtitles with proper Arabic shaping and active word highlight',
        },
        render: {
          title: 'Add Captions & Export Clips',
          description: 'Center crop, burn captions, normalize loudness to H.264 MP4',
        },
      },
    },
    review: {
      heading: 'Review Clips',
      clipsCountLabel: 'Generated Clips',
      previewPlaceholder: 'Rendered MP4 playback will appear here in Phase 3',
      aspectBadge: '9:16 Vertical • H.264 MP4',
      captionEditorLabel: 'Edit Captions',
      captionEditorHint:
        'Editing is scoped to fixing caption text and re-rendering this clip locally.',
      rerenderClipButton: 'Save & Re-export',
      rerenderSavedNote: 'Local clip re-render queued (Phase 0 UI preview).',
      saveClipButton: 'Download Clip',
      zipAllButton: 'Download All (ZIP)',
      newEpisodeButton: 'Process Another Episode',
      scoreLabel: 'Score',
      durationLabel: 'Duration',
      reasonLabel: 'Selection Reason',
    },
    developer: {
      aboutHeading: 'About the Developer',
      devName: 'Lamha Developer',
      devRole: 'AI Applications Developer',
      aboutBody:
        'Lamha is a desktop app that converts long podcast episodes into short vertical clips (9:16) with burned-in animated Arabic captions. Cutting, captioning and rendering happen locally, and your video is never uploaded to a server. When you use your own key, only the audio is sent to OpenAI for transcription; the text then comes back and the app finishes locally.',
      contactEmailLabel: 'Email',
      whatsappCta: 'Contact via WhatsApp',
      heading: 'Settings',
      apiKeyLabel: 'OpenAI API Key',
      apiKeyPlaceholder: 'sk-...',
      apiKeyHint: 'The key is encrypted and stored on this device only. It is never sent to the developer or saved in the database.',
      apiKeyActive: 'OpenAI key saved and ready',
      keyMissing: 'No OpenAI key added yet',
      localModeNotice:
        'Developer mode: local transcription is enabled on this machine, so you can create videos without an OpenAI key and at no cost.',
      modeTitle: 'Transcription mode',
      costNote:
        'Lamha is completely free, but transcription and clip selection run on your own OpenAI account. You pay OpenAI directly (about $0.006 per minute of audio, plus a tiny clip-selection cost). Transcription cannot start without a key.',
      getKeyButton: 'Get a key from OpenAI',
      invalidKeyError: 'Invalid key format. It must start with sk- and contain no spaces.',
      saveFailedError: 'Could not save the key on this device.',
      removeKeyButton: 'Remove key',
      keyRemovedNotice: 'Key removed from this device',
      saveButton: 'Save Settings',
      savedNotice: 'Saved',
      openLogsButton: 'Open Logs Folder',
      environmentTitle: 'Application Info',
      appVersionLabel: 'App Version',
      platformLabel: 'Platform / Arch',
      userDataLabel: 'User Data Path',
      hardwareIdLabel: 'Hardware ID',
    },
  },
  fr: {
    dir: 'ltr',
    brandName: 'Lamha',
    brandTagline: 'Extraits de podcast verticaux en arabe, rendus localement',
    header: {
      devButton: 'Réglages',
      screenPreviewLabel: 'Navigation',
    },
    screens: {
      preload: 'Préchargement',
      upload: 'Accueil',
      processing: 'Traitement',
      review: 'Réviser les extraits',
      developer: 'Réglages',
    },
    preload: {
      title: 'Initialisation de Lamha...',
      subtitle: 'Vérification des composants de traitement locaux',
      checking: 'Vérification de FFmpeg et de la base SQLite locale',
      skipToApp: "Continuer vers l'écran principal",
    },
    upload: {
      heading: 'Transformez votre épisode en extraits prêts à publier',
      subheading:
        'Sélectionnez un fichier vidéo local ou un lien YouTube pour obtenir 5 à 10 extraits 9:16 avec sous-titres arabes animés.',
      sourceFileTab: 'Fichier local',
      sourceYoutubeTab: 'Lien YouTube',
      dropTitle: 'Déposez votre fichier ici',
      dropHint: 'Formats pris en charge : MP4, MOV, MKV, WEBM',
      browseButton: 'Choisir un fichier',
      youtubePlaceholder: 'https://www.youtube.com/watch?v=...',
      youtubeHint: 'La durée et la taille sont vérifiées localement avant le téléchargement',
      selectedFileLabel: 'Fichier sélectionné :',
      clearFile: 'Retirer',
      dialectLabel: 'Dialecte du podcast',
      orDivider: 'ou',
      dialects: {
        darija: 'Darija marocaine',
        msa: 'Arabe standard moderne',
        gulf: 'Arabe du Golfe',
        egyptian: 'Arabe égyptien',
        levantine: 'Arabe levantin',
      },
      limitsLine: 'Durée maximale 2 heures, taille maximale 2 Go',
      overLimitError:
        'Ce fichier dépasse la limite technique (durée maximale 2 heures et 2 Go).',
      startButton: 'Générer les extraits',
      emptyInputError: 'Veuillez sélectionner une vidéo ou saisir un lien YouTube.',
      openSettingsButton: 'Ouvrir les réglages',
    },
    processing: {
      heading: 'Préparation de vos extraits',
      overallProgress: 'Progression globale',
      cancelButton: "Retour à l'accueil",
      statusDone: 'Terminé',
      statusRunning: 'En cours',
      statusPending: 'En attente',
      backgroundNote:
        'Vous pouvez quitter cette page. Vos résultats seront disponibles dans Mes projets.',
      stages: {
        ingest: {
          title: 'Importation du fichier',
          description: 'Contrôle via FFprobe et extraction audio locale',
        },
        transcribe: {
          title: 'Transcription audio',
          description: 'Horodatage précis selon le dialecte arabe sélectionné',
        },
        select_clips: {
          title: 'Sélection des meilleurs moments',
          description: '5 à 10 extraits de 20 à 60 s sans chevauchement',
        },
        captions: {
          title: 'Sous-titres arabes animés',
          description: 'Génération ASS avec mise en forme arabe et mot actif surligné',
        },
        render: {
          title: 'Ajout des sous-titres et export',
          description: 'Recadrage centré, incrustation des sous-titres et normalisation H.264',
        },
      },
    },
    review: {
      heading: 'Réviser les extraits',
      clipsCountLabel: 'Extraits générés',
      previewPlaceholder: 'La lecture MP4 apparaîtra ici à la phase 3',
      aspectBadge: '9:16 Vertical • H.264 MP4',
      captionEditorLabel: 'Modifier les sous-titres',
      captionEditorHint:
        'Seule la correction du texte des sous-titres et le rendu local de cet extrait sont disponibles.',
      rerenderClipButton: 'Enregistrer et ré-exporter',
      rerenderSavedNote: 'Re-rendu local enregistré (aperçu UI phase 0).',
      saveClipButton: 'Télécharger cet extrait',
      zipAllButton: 'Tout télécharger (ZIP)',
      newEpisodeButton: 'Traiter un autre épisode',
      scoreLabel: 'Score',
      durationLabel: 'Durée',
      reasonLabel: 'Raison du choix',
    },
    developer: {
      aboutHeading: 'À propos du développeur',
      devName: 'Développeur Lamha',
      devRole: 'Développeur d\'applications IA',
      aboutBody:
        "Lamha convertit les longs épisodes de podcast en extraits verticaux (9:16) avec des sous-titres arabes animés incrustés. Le découpage, le sous-titrage et le rendu sont locaux, et votre vidéo n'est jamais envoyée à un serveur. Avec votre propre clé, seul l'audio est envoyé à OpenAI pour la transcription, puis le texte revient et l'application termine le traitement en local.",
      contactEmailLabel: 'E-mail',
      whatsappCta: 'Contacter via WhatsApp',
      heading: 'Paramètres',
      apiKeyLabel: 'Clé API OpenAI',
      apiKeyPlaceholder: 'sk-...',
      apiKeyHint: "La clé est chiffrée et stockée uniquement sur cet appareil. Elle n'est jamais envoyée au développeur ni enregistrée dans la base de données.",
      apiKeyActive: 'Clé OpenAI enregistrée et prête',
      keyMissing: 'Aucune clé OpenAI ajoutée',
      localModeNotice:
        "Mode développeur : la transcription locale est activée sur cette machine, vous pouvez donc créer des vidéos sans clé OpenAI et sans frais.",
      modeTitle: 'Mode de transcription',
      costNote:
        "Lamha est entièrement gratuit, mais la transcription et la sélection des extraits utilisent votre propre compte OpenAI. Vous payez OpenAI directement (environ 0,006 $ par minute d'audio, plus un coût minime de sélection). La transcription ne peut pas démarrer sans clé.",
      getKeyButton: 'Obtenir une clé OpenAI',
      invalidKeyError: 'Format de clé invalide. Elle doit commencer par sk- et ne contenir aucun espace.',
      saveFailedError: "Impossible d'enregistrer la clé sur cet appareil.",
      removeKeyButton: 'Supprimer la clé',
      keyRemovedNotice: 'Clé supprimée de cet appareil',
      saveButton: 'Enregistrer',
      savedNotice: 'Enregistré',
      openLogsButton: 'Ouvrir le dossier des journaux',
      environmentTitle: "Informations sur l'application",
      appVersionLabel: 'Version',
      platformLabel: 'Plateforme / Arch',
      userDataLabel: 'Dossier AppData',
      hardwareIdLabel: 'ID matériel',
    },
  },
};
