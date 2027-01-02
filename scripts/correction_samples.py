"""Texts for the evaluation of corrections (evaluate_prompts.py).

A third of the texts is held out: a prompt must not be improved with them, and no other text contains their mistakes.
"""

from scripts.evaluation_samples import CorrectionSample, Mistake

CORRECTIONS = (
    CorrectionSample(
        "negative past",
        "昨日は学校に行かないでした。",
        (Mistake("行かないでした", ("行きませんでした", "行かなかった")),),
    ),
    CorrectionSample(
        "missing particles",
        "学校行く時、バス乗ります。",
        (Mistake("学校", ("学校に行く", "学校へ行く")), Mistake("バス", ("バスに乗", "バスで"))),
    ),
    CorrectionSample("na-adjective", "この部屋はきれくて、広いです。", (Mistake("きれくて", ("きれいで",)),)),
    CorrectionSample("i-adjective", "昨日の映画はとても面白いでした。", (Mistake("面白いでした", ("面白かった",)),)),
    CorrectionSample(
        "giving verb", "友達が私にプレゼントをあげました。", (Mistake("あげました", ("くれました", "くれた")),)
    ),
    CorrectionSample(
        "wrong verb", "新しい靴を着て、出かけました。", (Mistake("着て", ("履いて", "はいて")),), is_held_out=True
    ),
    CorrectionSample("correct, polite", "明日は休みなので、家でゆっくりするつもりです。"),
    CorrectionSample("correct, casual", "昨日食べたラーメン、めっちゃおいしかった！"),
    CorrectionSample("repeated subject", "私は学生です。私は二十歳です。私は東京に住んでいます。", unnatural=("私は",)),
    CorrectionSample("Chinese", "今天天气很好，我们去公园吧。", is_japanese=False),
    CorrectionSample(
        "letter in Kana",
        "ゆきさん、こんにちは。5がつに こうべへ いきます。わたしわ ゆきさんの りょうり お たべたいです。",
        (
            Mistake("わたしわ", ("わたしは", "私は", "わたし は")),
            Mistake("りょうり お", ("りょうり を", "りょうりを", "料理を", "りょうりが", "りょうり が", "料理が")),
        ),
        level="N5",
        is_held_out=True,
    ),
    CorrectionSample(
        "particles in an email",
        "7月に福岡を行きます。6週間、田中さんのレストランに働きます。エビのアレルギーあります。",
        (Mistake("福岡を", ("福岡に", "福岡へ")), Mistake("レストランに", ("レストランで", "レストランに勤め"))),
        debatable=("アレルギーあります",),
        level="N5",
    ),
    CorrectionSample(
        "greeting",
        "ゆきさん、こんにちわ。5がつに こうべえ いきます。",
        (
            Mistake("こんにちわ", ("こんにちは",)),
            Mistake("こうべえ", ("こうべへ", "こうべに", "神戸へ", "神戸に", "こうべ へ", "こうべ に")),
        ),
        level="N5",
    ),
    CorrectionSample(
        "wish",
        "あたまが いたいですから、休むたいです。",
        (Mistake("休むたい", ("休みたい", "やすみたい")),),
        level="N5",
    ),
    CorrectionSample(
        "place",
        "図書館に友だちと勉強します。そして、ひるごはんを食べます。",
        (Mistake("図書館に", ("図書館で", "としょかんで", "図書館に行って", "図書館へ行って", "勉強しに行きます")),),
        debatable=("そして",),
        level="N5",
    ),
    CorrectionSample(
        "negative adjective",
        "私の部屋は静かくないです。",
        (Mistake("静かくない", ("静かでは", "静かじゃ", "しずかじゃ", "しずかでは")),),
        level="N5",
    ),
    CorrectionSample(
        "meeting",
        "おばさんを あいたいです。",
        (
            Mistake(
                "おばさんを", ("おばさんに", "おばさんと", "おばに", "叔母に", "伯母に", "叔母さんに", "伯母さんに")
            ),
        ),
        level="N5",
    ),
    CorrectionSample(
        "correct, spaces",
        "いま とても あつい です。まいにち にほんごを べんきょうします。",
        debatable=("あつい です", "べんきょうします"),
        level="N5",
        is_held_out=True,
    ),
    CorrectionSample("correct, past", "きのうは友だちとゲームをしました。たのしかったです。", level="N5"),
    CorrectionSample(
        "casual past",
        "きのうは友だちとゲームをするした。でも、まけたから、くやしかっただ。",
        (
            Mistake("するした", ("をした", "をしました", "ゲームした")),
            Mistake(
                "くやしかっただ",
                (
                    "くやしかった。",
                    "くやしかったよ",
                    "くやしかったぜ",
                    "くやしかったぞ",
                    "くやしかったです",
                    "くやしかったんだ",
                    "くやしかったな",
                    "くやしかったね",
                    "悔しかった",
                ),
            ),
        ),
        level="N4",
    ),
    CorrectionSample(
        "adjective before から",
        "先週の宿題が難しいだったから、手伝ってください。",
        (Mistake("難しいだった", ("難しかった", "難しいから", "難しいので", "難しいですから", "むずかしかった")),),
        debatable=("先週の",),
        level="N4",
        is_held_out=True,
    ),
    CorrectionSample(
        "having",
        "明日は四時まで授業をあるから、四時半はどう？",
        (Mistake("授業をある", ("授業がある", "授業だから", "授業なので")),),
        level="N4",
    ),
    CorrectionSample(
        "becoming",
        "日本人と友だちをなりたいです。",
        (
            Mistake(
                "友だちをなりたい",
                ("友だちになりたい", "友達になりたい", "友だちを作りたい", "友だちがほしい", "友だちが欲しい"),
            ),
        ),
        level="N4",
    ),
    CorrectionSample(
        "の before a noun",
        "トイレに行くの時、電気をつけてください。",
        (Mistake("行くの時", ("行く時", "行くとき")),),
        level="N4",
    ),
    CorrectionSample(
        "と思います",
        "金曜日は行けますと思います。",
        (Mistake("行けます", ("行けると思",)),),
        level="N4",
        is_held_out=True,
    ),
    CorrectionSample(
        "switching off",
        "電気が消して、部屋を出ました。",
        (Mistake("電気が", ("電気を",)),),
        level="N4",
        is_held_out=True,
    ),
    CorrectionSample(
        "without doing",
        "傘を持たなくて出かけたので、雨にぬれてしまいました。",
        (
            Mistake(
                "持たなくて",
                (
                    "持たないで",
                    "持たずに",
                    "持っていかないで",
                    "持って行かないで",
                    "持っていかずに",
                    "持って行かずに",
                    "持っていかなかったので",
                    "持って行かなかったので",
                ),
            ),
        ),
        level="N4",
    ),
    CorrectionSample(
        "long vowel",
        "子どもたちがおうきくなったから、びっくりすると思うよ。",
        (Mistake("おうきく", ("おおきく", "大きく")),),
        level="N4",
    ),
    CorrectionSample(
        "correct, question", "道がわからなかったので、駅員さんに聞きました。", level="N4", is_held_out=True
    ),
    CorrectionSample("correct, casual reply", "返事、遅くなってごめんね。来週なら会えるよ。", level="N4"),
    CorrectionSample(
        "day at work",
        "今日は仕事が忙しいでしたが、六時に帰ることができました。報告書を作るのに、三時間がかかりました。上司に間違いを直してもらって、とても助けました。",
        (
            Mistake("忙しいでした", ("忙しかった",)),
            Mistake("助けました", ("助かりました", "助けられました", "助けになりました", "助けてもらいました")),
        ),
        debatable=("三時間が",),
        level="N3",
        is_held_out=True,
    ),
    CorrectionSample(
        "forgetting",
        "新しい漢字を覚えれば覚えるほど、前の漢字が忘れてしまいます。",
        (Mistake("漢字が", ("漢字を忘れ", "漢字は忘れ")),),
        debatable=("前の漢字",),
        level="N3",
    ),
    CorrectionSample(
        "deadline", "今週の水曜日まで返事をください。", (Mistake("水曜日まで", ("水曜日までに",)),), level="N3"
    ),
    CorrectionSample(
        "written",
        "カードに住所が書いています。",
        (Mistake("書いています", ("書いてあります", "書いてある", "書かれてい", "記載されています")),),
        level="N3",
    ),
    CorrectionSample(
        "entering",
        "工事の人が部屋を入って、換気扇を直しました。",
        (Mistake("部屋を", ("部屋に", "部屋へ", "部屋の中")),),
        level="N3",
    ),
    CorrectionSample(
        "good result",
        "急いだばかりに、電車に間に合いました。よかったです。",
        (
            Mistake(
                "ばかりに",
                (
                    "おかげで",
                    "急いだので",
                    "急いだから",
                    "急いだため",
                    "急いだら",
                    "急いだ結果",
                    "急いだかいがあって",
                    "急いだ甲斐があって",
                    "急いで行ったので",
                ),
            ),
        ),
        level="N3",
        is_held_out=True,
    ),
    CorrectionSample(
        "any time",
        "何か質問がありましたら、いつも連絡してください。",
        (Mistake("いつも", ("いつでも", "遠慮なく", "気軽に")),),
        level="N3",
        is_held_out=True,
    ),
    CorrectionSample(
        "meeting a friend",
        "駅で昔の友だちを会って、びっくりしました。",
        (Mistake("友だちを", ("友だちに", "友だちと", "友達に", "友達と", "友だちを見かけて")),),
        level="N3",
    ),
    CorrectionSample("correct, わけにはいかない", "同僚が休んでいるので、私まで休むわけにはいきません。", level="N3"),
    CorrectionSample(
        "correct, preparation",
        "会議は三時に始まるので、二時半までに資料を準備しておきます。",
        level="N3",
        is_held_out=True,
    ),
    CorrectionSample(
        "ところで",
        "いくら頑張ったところで、合格できるかもしれません。",
        (
            Mistake(
                "合格できるかもしれません",
                (
                    "合格できない",
                    "合格できません",
                    "合格はできない",
                    "合格できそうにありません",
                    "頑張れば",
                    "合格できるとは",
                    "合格できるはずが",
                    "合格できるわけが",
                    "合格できそうも",
                    "合格は難しい",
                    "合格は無理",
                ),
            ),
        ),
        level="N2",
    ),
    CorrectionSample(
        "report",
        "金曜日までに報告書を出さなければならないのに、間に合えるかどうか心配しています。",
        (Mistake("間に合える", ("間に合う", "間に合わせられる", "間に合いそう", "間に合わない")),),
        debatable=("ならないのに",),
        level="N2",
        is_held_out=True,
    ),
    CorrectionSample(
        "あげく",
        "忙しいあげく、日本語の勉強が先延ばしになってしまいました。",
        (
            Mistake(
                "忙しいあげく",
                (
                    "忙しいあまり",
                    "忙しさのあまり",
                    "忙しくて",
                    "忙しいため",
                    "忙しかったため",
                    "忙しすぎて",
                    "忙しいせいで",
                    "忙しいので",
                    "忙しかったので",
                    "忙しさのため",
                    "忙しさのせいで",
                    "忙しかったせいで",
                    "忙しいから",
                    "忙しかったから",
                    "忙しさで",
                    "忙しさから",
                    "忙しさにかまけて",
                    "多忙のため",
                    "多忙で",
                    "忙しく、",
                ),
            ),
        ),
        level="N2",
    ),
    CorrectionSample(
        "point of view",
        "お客様の立場によって考えることが大切です。",
        (
            Mistake(
                "立場によって",
                (
                    "立場に立って",
                    "立場になって",
                    "立場で",
                    "立場から",
                    "立場に立ち",
                    "立場にたって",
                    "立場になり",
                    "立場を考え",
                    "立場に応じて",
                    "立場に立った",
                    "お客様の視点",
                    "お客様の目線",
                    "お客様の身になって",
                ),
            ),
        ),
        level="N2",
        is_held_out=True,
    ),
    CorrectionSample(
        "conclusion",
        "彼女は約束を必ず守る人だから、遅れるわけです。",
        (
            Mistake(
                "遅れるわけです",
                (
                    "遅れるわけがありません",
                    "遅れるはずがありません",
                    "遅れるわけがない",
                    "遅れるはずがない",
                    "遅れるわけはありません",
                    "遅れるはずはありません",
                    "遅れないはずです",
                    "遅れることは",
                    "遅れないわけです",
                    "遅れるわけない",
                    "遅れるはずない",
                    "遅れません",
                    "遅れないでしょう",
                    "遅れないと思います",
                ),
            ),
        ),
        level="N2",
    ),
    CorrectionSample("correct, 一方", "最近、仕事の量が増える一方です。", level="N2"),
    CorrectionSample(
        "correct, につれて", "日本語が上達するにつれて、会話が楽しくなってきました。", level="N2", is_held_out=True
    ),
    CorrectionSample("correct, かねない", "飲みすぎると、体に悪い影響を与えかねません。", level="N2"),
    CorrectionSample(
        "correct, にもかかわらず",
        "雨が降っているにもかかわらず、大勢の人が集まりました。",
        level="N2",
        is_held_out=True,
    ),
    CorrectionSample(
        "application",
        "履歴書を添付しましたので、ご確認してください。お返事をお待ちになります。",
        (
            Mistake(
                "ご確認してください",
                (
                    "ご確認ください",
                    "ご確認いただ",
                    "ご確認のほど",
                    "ご確認をお願い",
                    "ご確認お願い",
                    "ご確認願います",
                    "ご査収",
                    "、確認してください",
                    "ご覧ください",
                ),
            ),
            Mistake(
                "お待ちになります",
                (
                    "お待ちしております",
                    "お待ちしています",
                    "お待ち申し上げ",
                    "お待ちいたし",
                    "お待ちします",
                    "待っております",
                    "待っています",
                    "お返事をいただけ",
                    "お返事いただけ",
                ),
            ),
        ),
        debatable=("添付しました",),
        level="N1",
        is_held_out=True,
    ),
    CorrectionSample(
        "experience",
        "貴社の決済サービスをご利用になった経験がございます。",
        (
            Mistake(
                "ご利用になった", ("使わせて", "利用した", "利用させて", "利用いたし", "使用した", "使った", "活用した")
            ),
        ),
        level="N1",
    ),
    CorrectionSample(
        "respect",
        "原文のリズムに尊重しながら訳したいと考えております。",
        (Mistake("リズムに", ("リズムを", "リズムに配慮", "リズムに忠実", "リズムに沿")),),
        level="N1",
    ),
    CorrectionSample(
        "saying",
        "先生が仰されたように、資料を修正いたしました。",
        (
            Mistake(
                "仰された",
                (
                    "おっしゃった",
                    "仰った",
                    "言われた",
                    "おっしゃいました",
                    "仰いました",
                    "おっしゃる",
                    "仰る",
                    "仰せ",
                    "ご指摘",
                ),
            ),
        ),
        level="N1",
        is_held_out=True,
    ),
    CorrectionSample(
        "call back",
        "申し訳ございません。社長はただいま席を外しておりますので、戻り次第、お電話なさいます。",
        (
            Mistake(
                "お電話なさいます",
                (
                    "電話いたします",
                    "お電話申し上げ",
                    "お電話します",
                    "電話するよう",
                    "電話を差し上げ",
                    "電話差し上げ",
                    "電話させ",
                    "お電話をいたします",
                    "お電話をさせて",
                    "連絡いたします",
                    "連絡差し上げ",
                    "連絡を差し上げ",
                    "連絡させ",
                ),
            ),
        ),
        debatable=("ので",),
        level="N1",
    ),
    CorrectionSample(
        "documents",
        "部長、先日お送りした資料はもう拝見なさいましたか。",
        (
            Mistake(
                "拝見なさいました",
                (
                    "ご覧になりました",
                    "お読みになりました",
                    "お読みいただけました",
                    "ご覧いただけました",
                    "ご覧くださいました",
                    "ご確認いただけました",
                    "ご覧いただきました",
                    "ご確認いただきました",
                    "ご確認くださいました",
                    "ご確認になりました",
                    "お目通し",
                    "見ていただけました",
                    "見てくださいました",
                    "目を通して",
                ),
            ),
        ),
        level="N1",
    ),
    CorrectionSample(
        "correct, hotel",
        "ご予約いただいてありがとうございます。お荷物はフロントでお預かりいたします。",
        debatable=("いただいて",),
        level="N1",
        is_held_out=True,
    ),
    CorrectionSample(
        "correct, まい",
        "読者に不自然な印象を与えては、元も子もありますまい。",
        debatable=("ありますまい", "与えては"),
        level="N1",
        is_held_out=True,
    ),
    CorrectionSample("correct, delay", "弊社の都合により、納期が三日ほど遅れる見込みでございます。", level="N1"),
    CorrectionSample(
        "correct, ざるを得ない", "彼の発言は、誤解を招くおそれがあると言わざるを得ない。", level="N1", is_held_out=True
    ),
    CorrectionSample("correct, なくして", "この計画は、関係者の協力なくしては実現し得ない。", level="N1"),
)
