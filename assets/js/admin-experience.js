// Experience entries are edited locally and saved as one ordered list.
var experienceData = [];
var experienceFields = [['period', '时间'], ['title', '职位'], ['org', '机构'], ['description', '描述']];

function renderExperience() {
  var list = document.getElementById('experience-list');
  list.replaceChildren();
  experienceData.forEach(function(item, index) {
    var card = document.createElement('div');
    card.className = 'card';
    experienceFields.forEach(function(field) {
      var group = document.createElement('div');
      group.className = 'form-group';
      var label = document.createElement('label');
      label.textContent = field[1];
      var input = document.createElement(field[0] === 'description' ? 'textarea' : 'input');
      input.value = item[field[0]] || '';
      input.addEventListener('input', function() { item[field[0]] = input.value; markDirty(); });
      label.appendChild(input);
      group.appendChild(label);
      card.appendChild(group);
    });
    var remove = document.createElement('button');
    remove.className = 'btn';
    remove.textContent = '删除';
    remove.addEventListener('click', function() { experienceData.splice(index, 1); markDirty(); renderExperience(); });
    card.appendChild(remove);
    list.appendChild(card);
  });
}
async function loadExperience() {
  try { experienceData = await api('GET', '/api/experience'); renderExperience(); }
  catch (e) { toast(e.message, true); }
}
function addExperience() {
  experienceData.push({period: '', title: '', org: '', description: ''});
  markDirty();
  renderExperience();
}
async function saveExperience() {
  try { await api('PUT', '/api/experience', experienceData); markClean(); toast('经历已保存'); }
  catch (e) { toast(e.message, true); }
}
