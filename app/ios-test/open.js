const answer = http.get(OPENER + "/?" + encodeURIComponent(PAGE));
if (!answer.ok) throw new Error("the opener answered " + answer.status);
