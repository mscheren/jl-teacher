// The functions of the app. `id` is the kind of the sessions in the API and the first part of the address.

export const FEATURES = [
  {
    id: "kanji",
    title: "Kanji Renderer",
    description: "Render Kanji from an image with readings and meanings.",
    icon: "scan",
    newLabel: "New analysis",
    emptyList: "No analyses yet.",
    deleteQuestion: (name) => `Delete the analysis "${name}" with its image and chat?`,
  },
  {
    id: "correction",
    title: "Text Correction",
    description: "Have a Japanese text checked, with an explanation for every mistake.",
    icon: "check",
    newLabel: "New analysis",
    emptyList: "No analyses yet.",
    deleteQuestion: (name) => `Delete the analysis "${name}" with its text and chat?`,
  },
  {
    id: "conversation",
    title: "Conversation Partner",
    description: "Practise a situation in Japanese by voice or text.",
    icon: "bubble",
    newLabel: "New conversation",
    emptyList: "No conversations yet.",
    deleteQuestion: (name) => `Delete the conversation "${name}"?`,
  },
  {
    id: "dictionary",
    title: "Dictionary",
    description: "Describe a word in Japanese or English to find it, with a definition in Japanese.",
    icon: "book",
    newLabel: "New word",
    emptyList: "No words yet.",
    deleteQuestion: (name) => `Delete the word "${name}" with its chat?`,
  },
];

/** The function with this id, or null. */
export const featureById = (id) => FEATURES.find((feature) => feature.id === id) ?? null;
