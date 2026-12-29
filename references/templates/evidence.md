# Комплект свидетельств для критической логики

[Правила пяти уровней](../verification.md) действуют с любым инструментом. Для профиля конечной модели с полным охватом запусти локальную сверку, когда для неё есть данные. В исходном комплекте используй scripts/check_evidence.py. В установленном проекте запусти команду из его корня.

~~~sh
python3 -B .aicif/check_evidence.py plan.json packet.json --revision R7
~~~

Возьми идентификатор текущей версии из проверяемого артефакта. План храни отдельно от результатов и заморозь до запуска. Ниже учебная модель допуска с одним входным действием. Пример синтетический. Нельзя использовать вымышленные ссылки в настоящей проверке.

~~~json
{
  "revision": "R7", "author": "developer", "contract": "decision-v2",
  "bounds": "one event, permit yes/no",
  "actions": ["submit"], "properties": ["onlyAuthorized", "completeWhenAllowed"],
  "mutants": ["ignorePermit", "neverSubmit"],
  "traces": {
    "allow": {"result": "submitted", "effects": ["send"]},
    "deny": {"result": "blocked", "effects": []}
  }
}
~~~

Используй точно перечисленные поля в обоих файлах. Неизвестные или пропущенные поля оставляют проверку открытой. Заполни второй файл по журналам. В ref дай проверяемый адрес доказательства соответствующего уровня. Условия должны относиться к одной ревизии. Указывай фактические действия и проверенные свойства. В witnessed входят только свойства, для которых достигнуты условия срабатывания. В warnings перечисли неразрешённые предупреждения. В actual сохрани порядок и повторы внешних операций.

~~~json
{
  "requirements": {"revision":"R7","ref":"contract.md","passed":true,"contract":"decision-v2","positive":"permit","negative":"no-permit"},
  "model": {"revision":"R7","ref":"graph.log","passed":true,"complete":true,"bounds":"one event, permit yes/no","actions":["submit"],"properties":["onlyAuthorized","completeWhenAllowed"],"witnessed":["onlyAuthorized","completeWhenAllowed"],"skipped":[],"warnings":[]},
  "mutations": {"revision":"R7","ref":"mutations.log","passed":true,"control":true,"killed":["ignorePermit","neverSubmit"],"survived":[]},
  "replay": {"revision":"R7","ref":"effects.log","passed":true,"actual":{"allow":{"result":"submitted","effects":["send"]},"deny":{"result":"blocked","effects":[]}}},
  "review": {"revision":"R7","ref":"review.md","passed":true,"reviewer":"reviewer","independent":true,"holdout":true,"agreements_checked":true,"critical":[]}
}
~~~

Код 0 означает структурное совпадение переданных данных, 1 — незакрытую проверку, 2 — ошибку входа или аргументов. Сверка не запускает доказатель, не читает содержимое ссылок и не удостоверяет личность. Проверь первоисточники, подлинность плана, независимость, выводы по всем полям и фактический выигрыш отдельно. Противоречия требуют разбора даже при коде 0. При ином профиле проверки сохрани эквивалентные свидетельства в карточке. Автоматического выпуска нет.
