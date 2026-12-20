 if(data.invalid_count && !document.getElementById('recoveryNotice')){
  const notice=document.createElement('p');
  notice.id='recoveryNotice';
  notice.setAttribute('role','alert');
  notice.textContent=data.invalid_count+' unreadable saved entries hidden. Stop the viewer and back up the workspace before restoring a known-good copy. Other views remain available.';
  document.body.prepend(notice);
 }
